import argparse,csv,json,re,unicodedata
from collections import Counter
from pathlib import Path
from amazon_search.video.youtube_data import YouTubeClient,YouTubeError

QUERIES=[
 'Beurer TL95','Innolux Lucia LED bright light','Lumie Brazil light box',
 'white light therapy lamp lux meter distance test','SAD lamp glare flicker comparison',
 'bright light therapy desk computer eyes melanopic EDI','light therapy lamp long term review',
 'Tageslichtlampe Lux Messung Vergleich','lampe luminotherapie mesure lux distance',
 'lampada luminoterapia lux misurazione distanza','kirkasvalolamppu lux mittaus',
 '\u9ad8\u7167\u5ea6\u5149\u7642\u6cd5 \u30e9\u30a4\u30c8 \u7167\u5ea6 \u6e2c\u5b9a',
 'red light therapy panel irradiance measurement','fotobiomodulazione luce rossa test',
 'bright light therapy red light therapy difference']
PATTERNS={
 'modello':r'\bTL[ -]?95\b|(?:Innolux\s+Lucia|Lucia\s+LED)|\bLumie Brazil\b',
 'luce_bianca':r'bright light therapy|light box|SAD lamp|daylight therapy|tageslichtlampe|luminoth[eé]rapie|luminoterapia|kirkasvalo',
 'luce_rossa':r'red light therapy|photobiomodulation|fotobiomodulazione|luce rossa|near.infrared',
 'misura':r'lux\s*(?:meter|test|messung)|luxmeter|luxm[eè]tre|\b\d[\d.,]*\s*lux\b',
 'circadiano':r'circadian|circadien|melanopic|melanopsin|chronotherapy',
 'protocollo':r'\b\d+(?:[.,]\d+)?\s*(?:cm|inches|centimetres|centimeters)\b',
}
def signals(value):
 return {k: m.group() for k,pat in PATTERNS.items() if (m:=re.search(pat,value,re.I))}
def classify(title,description,segments):
 evidence={'titolo':signals(title),'descrizione':signals(description)}
 tags=set(evidence['titolo'])|set(evidence['descrizione'])
 if not (tags & {'modello','luce_bianca','luce_rossa'}) or ('modello' in tags and not {'misura','protocollo'} <= tags):
  hits=[]
  for seg in segments:
   match=signals(seg.get('text',''))
   if match and len(hits)<12: hits.append({'second':seg.get('t'),'segnali':match})
   tags.update(match)
  if hits:evidence['trascrizione']=hits
 categories=[]
 if 'modello' in tags:categories.append('modello_obiettivo')
 if 'luce_bianca' in tags:categories.append('luce_bianca')
 if 'luce_rossa' in tags:categories.append('luce_rossa')
 if 'circadiano' in tags:categories.append('circadiano')
 if 'misura' in tags:categories.append('pista_misura')
 return categories or ['da_rivedere'],evidence

def main():
 ap=argparse.ArgumentParser()
 ap.add_argument('--pages',type=int,default=3)
 ap.add_argument('--query',action='append',help='Run only these custom queries; repeat for multiple queries')
 ap.add_argument('--offline',action='store_true',help='Rebuild from cached metadata and web discoveries')
 ap.add_argument('--out',type=Path,required=True)
 a=ap.parse_args()
 queries=QUERIES if a.query is None else list(dict.fromkeys(
  unicodedata.normalize('NFC',query.strip()) for query in a.query))
 if any(not q or '\ufffd' in q or any(unicodedata.category(ch)=='Cs' for ch in q) for q in queries):
  ap.error('Query vuota o con caratteri di sostituzione Unicode')
 a.out.mkdir(parents=True,exist_ok=True)
 base=Path.home()/'amazon_search_out'
 seed=json.loads((base/'light_therapy_spiegazione/youtube_candidati_estesi.json').read_text(encoding='utf8'))
 transcripts=json.loads((base/'light_therapy_video_2026-12-09/trascrizioni_timestamp.json').read_text(encoding='utf-8-sig'))
 checkpoint=a.out/'checkpoint.json'
 state=json.loads(checkpoint.read_text(encoding='utf8')) if checkpoint.exists() else {'query':{},'ids':list(dict.fromkeys([v['id'] for v in seed['videos']]+list(transcripts)))}
 def save():
  tmp=checkpoint.with_suffix('.tmp');tmp.write_text(json.dumps(state,ensure_ascii=False),encoding='utf8');tmp.replace(checkpoint)
 web_file=a.out/'metadata_video_web.json'
 web=json.loads(web_file.read_text(encoding='utf8')) if web_file.exists() else {}
 channel_file=a.out/'metadata_video_canali.json'
 channel=json.loads(channel_file.read_text(encoding='utf8')) if channel_file.exists() else {}
 if channel:
  state['channel_ids']=sorted(set(state.get('channel_ids',[]))|set(channel))
  state['ids']=list(dict.fromkeys(state['ids']+list(channel)))
  save()
 if web:
  state['web_ids']=sorted(set(state.get('web_ids',[]))|set(web))
  state['ids']=list(dict.fromkeys(state['ids']+list(web)))
  save()
 c=None if a.offline else YouTubeClient()
 budget_exhausted=False
 for query in (() if a.offline else queries):
  q=state['query'].setdefault(query,{'pages':[],'next':None,'exhausted':False})
  while not q['exhausted'] and len(q['pages'])<a.pages:
   params={'part':'snippet','type':'video','maxResults':50,'q':query}
   if q['next']:params['pageToken']=q['next']
   try:r=c.request('search',params)
   except YouTubeError as e:
    budget_exhausted='Budget locale' in str(e)
    q['error']=str(e);save();break
   q.pop('error',None)
   ids=[v['id']['videoId'] for v in r.get('items',[]) if v.get('id',{}).get('videoId')]
   new=len(set(ids)-set(state['ids']))
   state['ids']=list(dict.fromkeys(state['ids']+ids))
   q['pages'].append({'ids':ids,'nuovi':new})
   q['next']=r.get('nextPageToken');q['exhausted']=not q['next']
   save()
   print(query,len(q['pages']),new,flush=True)
  if budget_exhausted:break
 cache={v['id']:v for v in seed['videos']}
 metadata=a.out/'metadata.json'
 if metadata.exists():cache.update(json.loads(metadata.read_text(encoding='utf8')))
 missing=[i for i in state['ids'] if i not in cache]
 cache.update(web)
 cache.update(channel)
 missing=[i for i in missing if i not in cache]
 for start in range(0,len(missing),50) if c else ():
  for v in c.videos(missing[start:start+50]):cache[v['id']]=v
  metadata.write_text(json.dumps(cache,ensure_ascii=False),encoding='utf8')
 rows=[]
 for vid in state['ids']:
  v=cache.get(vid,{});s=v.get('snippet',{})
  categories,evidence=classify(s.get('title',''),s.get('description',''),transcripts.get(vid,[]))
  rows.append({'id':vid,'url':'https://www.youtube.com/watch?v='+vid,'titolo':s.get('title',''),'categorie':' | '.join(categories),'prove':json.dumps(evidence,ensure_ascii=False)})
 with (a.out/'catalogo.csv').open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
 print(len(rows),Counter(r['categorie'] for r in rows),flush=True)
if __name__=='__main__':main()
