"""Inspect a bounded batch of ambiguous videos through public comments."""
import argparse
import csv
import json
from pathlib import Path

from amazon_search.video.video_census import signals
from amazon_search.video.youtube_data import YouTubeClient, YouTubeError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--limit', type=int, default=8)
    args = parser.parse_args()
    output = args.folder / 'indizi_commenti.json'
    results = json.loads(output.read_text(encoding='utf8')) if output.exists() else {}
    with (args.folder / 'catalogo.csv').open(encoding='utf-8-sig', newline='') as source:
        rows = list(csv.DictReader(source))
    candidates = [
        row for row in rows
        if row['id'] not in results and row['titolo'] and (
            'modello_obiettivo' in row['categorie'] or row['categorie'] == 'pista_misura'
        ) and 'trascrizione' not in json.loads(row['prove'])
    ]
    candidates.sort(key=lambda row: 'modello_obiettivo' not in row['categorie'])
    client = YouTubeClient()
    for row in candidates[:args.limit]:
        vid = row['id']
        try:
            comments = client.request('commentThreads', {
                'part': 'snippet', 'videoId': vid, 'maxResults': 20,
                'textFormat': 'plainText', 'order': 'relevance',
            }).get('items', [])
            hits = []
            for item in comments:
                comment = item['snippet']['topLevelComment']
                detected = signals(comment['snippet'].get('textDisplay', ''))
                if detected:
                    hits.append({'id': comment['id'], 'segnali': detected})
            results[vid] = {'examined': len(comments), 'signals': hits,
                            'status': 'indizi_pubblici_non_verificati'}
        except YouTubeError as error:
            results[vid] = {'status': 'non_disponibile', 'error': str(error)}
        temp = output.with_suffix('.tmp')
        temp.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf8')
        temp.replace(output)
    print(json.dumps({'videos': len(results), 'examined': sum(x.get('examined', 0) for x in results.values()),
                      'with_signals': sum(bool(x.get('signals')) for x in results.values())}))


if __name__ == '__main__':
    main()
