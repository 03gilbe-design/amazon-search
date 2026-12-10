#!/usr/bin/env python3
"""Amazon product search CLI.

Usage:
  amazon-search "subwoofer 200W" --max-price 120 --min-stars 4 --specs
  amazon-search "collare cervicale" --dedup --criteria "regolabile,traspirante" --junk "cuscino"
  amazon-search --quota
"""
import subprocess
import sys
from pathlib import Path

import click
from rich.console import Console
from rich.table import Table

console = Console()


def _open_browser(path: Path) -> None:
    try:
        subprocess.run(["termux-open", str(path)], check=False, timeout=10)
    except FileNotFoundError:
        pass  # termux-open not available, just print path


def _parse_kv_list(raw: str | None) -> list[str]:
    """"a,b,c" -> ["a","b","c"], "" / None -> []"""
    if not raw:
        return []
    return [s.strip() for s in raw.split(",") if s.strip()]


@click.command(context_settings={"help_option_names": ["-h", "--help"]})
@click.argument("query", required=False, default=None)
@click.option("--max-price", type=float, default=None, help="Prezzo massimo in €")
@click.option("--budget", type=float, default=None, help="Budget (usato da AI per ranking)")
@click.option("--min-stars", type=float, default=None, help="Stelle minime (es: 4.0)")
@click.option("--results", type=int, default=15, show_default=True, help="N. risultati da cercare")
@click.option("--specs", is_flag=True, help="Fetch specifiche tecniche top 6 (costa crediti Canopy)")
@click.option("--dedup", is_flag=True, help="Rileva stesso prodotto rivenduto a prezzi diversi (pHash foto, N download extra)")
@click.option("--montage", "make_montage", is_flag=True, help="Salva griglia numerata thumbnail per revisione visiva, IN PIÙ al report")
@click.option("--criteria", default=None, help="Criteri feature-fit, es: 'regolabile,traspirante,sostiene mento' (match su titolo+specs, più forte con --specs)")
@click.option("--junk", "junk", default=None, help="Categorie da escludere (negative sampling), es: 'cuscino,pillow' — esclusi mostrati in report, non nascosti")
@click.option("--pull-asin", "pull_asins", default=None, help="ASIN specifici da includere sempre (comma-separated), bypassano il filtro --junk")
@click.option("--suggest-queries", is_flag=True, help="Suggerisce query alternative (gratis, deterministico + AI se disponibile)")
@click.option("--categorize", "category_defs", default=None, help="Sotto-categorie per titolo, es: 'Gonfiabile:gonfiabile,inflatable|Rigido:rigido,semirigido' (ordine=priorità, primo match vince)")
@click.option("--categorize-preset", "category_preset", default=None, help="Usa un set di categorie predefinito da config_search.CATEGORY_PRESETS (es: 'neck')")
@click.option("--deep-dedup", is_flag=True, help="Trova lo stesso prodotto RIFOTOGRAFATO in scene diverse (SIFT, lento, richiede opencv) — oltre a foto identiche e misure")
@click.option("--price-bands", "price_bands", default=None, help="Fasce prezzo per ricerche multiple, es: '5-15,15-30,30-60' — 1 ricerca (1 credito) per fascia, pool più grande e bilanciato")
@click.option("--no-llm", is_flag=True, help="Salta AI ranking e comparazione")
@click.option("--no-open", is_flag=True, help="Non aprire il browser")
@click.option("--domain", default="IT", show_default=True, help="Marketplace Amazon (es: IT, DE, UK)")
@click.option("--quota", "show_quota", is_flag=True, help="Mostra quota API ed esci")
@click.option("--cache-status", "show_cache", is_flag=True, help="Mostra cache status ed esci")
@click.option("--clear-cache", is_flag=True, help="Svuota cache ed esci")
@click.option("--test", is_flag=True, help="Esegui test suite (3 ricerche predefinite)")
@click.option("--log-summary", is_flag=True, help="Mostra riassunto log ed esci")
@click.option("--clear-log", is_flag=True, help="Svuota log ed esci")
@click.option("--discover-video", type=click.Path(exists=True, dir_okay=False, path_type=Path),
              help="Scopri criteri da un archivio JSON di trascrizioni con timestamp")
@click.option("--discovery-output", type=click.Path(dir_okay=False, path_type=Path))
@click.option("--video-id", "video_ids", multiple=True, help="Limita la scoperta a questi video")
@click.option("--from-second", type=click.FloatRange(min=0), default=0.0)
@click.option("--discovery-windows", type=click.IntRange(min=1), default=6, show_default=True)
@click.option("--video-research", type=click.Path(file_okay=False, path_type=Path),
              help="Ricerca recensioni e trascrizioni nella cartella indicata")
def main(query, max_price, budget, min_stars, results, specs, dedup, make_montage,
         criteria, junk, pull_asins, suggest_queries, category_defs, category_preset,
         deep_dedup, price_bands, no_llm, no_open, domain,
         show_quota, show_cache, clear_cache, test, log_summary, clear_log,
         discover_video, discovery_output, video_ids, from_second, discovery_windows,
         video_research):
    """Cerca prodotti su Amazon e apre i risultati nel browser."""
    if video_research:
        if not query:
            raise click.UsageError("Specifica categoria o scenario da ricercare")
        from amazon_search.video import video_review
        queries = [query + suffix for suffix in
                   (" review test", " comparison real test", " problems measurement")]
        videos = video_review.search_videos(queries, str(video_research),
                                             target=min(results, 50), per_query=min(results, 20))
        count = video_review.fetch_transcripts(str(video_research))
        click.echo(f"{len(videos)} video · {count} nuove trascrizioni · {video_research}")
        archive = video_research / "trascrizioni_timestamp.json"
        keys = video_review._all_groq_keys()
        if archive.exists() and keys and not no_llm:
            from itertools import cycle
            import httpx
            from amazon_search.video.video_discovery import discover
            key_cycle = cycle(keys)
            import hashlib
            fingerprint = hashlib.sha256(archive.read_bytes() + query.encode("utf-8")).hexdigest()[:12]
            output = video_research / f"criteri_video_{fingerprint}.json"
            try:
                with httpx.Client(timeout=12) as client:
                    report = discover(archive, output, query, (), 0, discovery_windows,
                                      lambda prompt: video_review._groq_json(
                                          client, prompt, key_cycle, len(keys)))
                pending = sum(item["status"] != "processed" for item in report["windows"].values())
                click.echo(f"{len(report['findings'])} criteri · {pending} finestre incomplete · {output}")
            except ValueError as exc:
                raise click.ClickException(str(exc)) from exc
        elif not archive.exists():
            click.echo("Nessuna trascrizione con timestamp: criteri non estratti")
        return
    if discover_video:
        from itertools import cycle

        import httpx

        from amazon_search.video.video_discovery import discover
        from amazon_search.video.video_review import _all_groq_keys, _groq_json

        if not query or not discovery_output or no_llm:
            raise click.UsageError("Specifica scenario d'uso e --discovery-output; serve il modello")
        keys = _all_groq_keys()
        if not keys:
            raise click.ClickException("Nessuna credenziale Groq configurata")
        key_cycle = cycle(keys)
        try:
            with httpx.Client(timeout=12) as client:
                report = discover(discover_video, discovery_output, query, video_ids,
                                  from_second, discovery_windows,
                                  lambda prompt: _groq_json(client, prompt, key_cycle, len(keys)))
        except (ValueError, OSError) as exc:
            raise click.ClickException(str(exc)) from exc
        processed = sum(entry["status"] == "processed" for entry in report["windows"].values())
        total = len(report["windows"])
        click.echo(f"{len(report['findings'])} evidenze · {processed}/{total} segmenti elaborati · {discovery_output}")
        if processed < total:
            raise click.ClickException("Analisi parziale. Ripeti lo stesso comando per riprovare i segmenti incompleti")
        return

    from amazon_search import quota as q
    from amazon_search import cache

    if show_quota:
        console.print(f"[bold]Quota API Amazon Search:[/bold]")
        console.print(q.status_all())
        console.print("[dim]serpapi/canopy: reset il 1° del mese | searchapi: crediti totali[/dim]")
        return

    if show_cache:
        console.print(f"[bold]{cache.status()}[/bold]")
        return

    if clear_cache:
        cache.clear_all()
        console.print("[green]✓ Cache svuotato[/green]")
        return

    from amazon_search import logger as log_module
    from amazon_search.amazon import config_search

    if log_summary:
        log_module.print_summary()
        return

    if clear_log:
        log_module.clear_logs()
        console.print("[green]✓ Log svuotato[/green]")
        return

    if test:
        console.print("[bold]Test suite — 3 ricerche predefinite[/bold]\n")
        from amazon_search.amazon.searcher import AmazonSearcher
        searcher = AmazonSearcher()
        for i, test_cfg in enumerate(config_search.TEST_QUERIES, 1):
            try:
                console.print(f"[{i}] {test_cfg['query']}")
                products = searcher.search(
                    test_cfg["query"],
                    max_results=test_cfg["results"],
                    max_price=test_cfg["max_price"],
                    min_stars=test_cfg["min_stars"],
                    domain=domain,
                )
                console.print(f"    → {len(products)} prodotti trovati")
            except Exception as e:
                console.print(f"    [red]✗ {e}[/red]")
        console.print("\n[dim]Log salvato in ~/.amazon_search_log.jsonl[/dim]")
        return

    if not query:
        console.print("[red]Specifica una query. Es: amazon-search \"subwoofer 200W\"[/red]")
        sys.exit(1)

    from amazon_search.amazon import pipeline
    from amazon_search.amazon.html_gen import generate_report

    criteria_list = _parse_kv_list(criteria)
    junk_list = _parse_kv_list(junk)
    pull_list = _parse_kv_list(pull_asins)
    categories = None
    if category_preset:
        from amazon_search.amazon.config_search import CATEGORY_PRESETS
        categories = CATEGORY_PRESETS.get(category_preset)
        if categories is None:
            console.print(f"[red]Preset '{category_preset}' sconosciuto. Disponibili: {', '.join(CATEGORY_PRESETS)}[/red]")
            sys.exit(1)
    elif category_defs:
        categories = {}
        for chunk in category_defs.split("|"):
            if ":" not in chunk:
                continue
            name, kws = chunk.split(":", 1)
            categories[name.strip()] = _parse_kv_list(kws)

    with console.status(f"[bold green]Cercando '{query}' su Amazon.{domain}...[/bold green]"):
        try:
            result = pipeline.run(
                query,
                max_price=max_price, min_stars=min_stars, n=results, domain=domain,
                specs=specs, dedup=dedup, rank=not no_llm, budget=budget,
                criteria={c: [c] for c in criteria_list} if criteria_list else None,
                junk_patterns={j: [j] for j in junk_list} if junk_list else None,
                pull_asins=pull_list or None,
                suggest_queries=suggest_queries,
                categories=categories,
                deep_image_match=deep_dedup,
                price_bands=[tuple(map(float, b.split("-"))) for b in price_bands.split(",")]
                            if price_bands else None,
            )
        except Exception as e:
            console.print(f"[red]Errore ricerca: {e}[/red]")
            sys.exit(1)

    if not result.products:
        console.print("[yellow]0 prodotti trovati. Prova una query diversa o rimuovi i filtri.[/yellow]")
        return

    if result.excluded:
        console.print(f"[dim]negative sampling: {len(result.excluded)} esclusi (vedi report per i motivi)[/dim]")
    if result.families:
        n_flagged = sum(1 for f in result.families if f["spread"] and f["spread"] > 2)
        console.print(f"[dim]dedup: {len(result.families)} famiglie foto-simile, {n_flagged} con differenza di prezzo rilevante[/dim]")

    montage_path = None
    if make_montage:
        from amazon_search.amazon import imagecache
        from amazon_search.amazon.montage import build_montage
        paths = {p.asin: imagecache.local_path(p.asin, domain=domain.lower())
                 for p in result.products if p.asin}
        paths = {a: fp for a, fp in paths.items() if fp}
        if paths:
            out_dir = Path.home() / "amazon_search_reports"
            out_dir.mkdir(exist_ok=True)
            price_lookup = {p.asin: p.price for p in result.products}
            items = [{"image": fp, "label": f"€{price_lookup.get(a) or '?'}"} for a, fp in paths.items()]
            montage_path = build_montage(items, out_dir / "montage.png", cols=5)
            console.print(f"[dim]montage salvato: {montage_path} (embedded nel report)[/dim]")

    # Print quick table
    table = Table(title=f"Amazon.{domain} — {query}", show_header=True, header_style="bold cyan")
    table.add_column("#", style="dim", width=3)
    table.add_column("Prodotto", min_width=30, max_width=50)
    table.add_column("Prezzo", justify="right", style="yellow")
    table.add_column("Stelle", justify="center")
    table.add_column("Reviews", justify="right", style="dim")
    table.add_column("Prime", justify="center")

    for i, p in enumerate(result.products, 1):
        from amazon_search.amazon.html_gen import _stars
        table.add_row(
            str(i),
            p.title[:50],
            p.price_str or "N/D",
            _stars(p.stars),
            f"{p.reviews:,}" if p.reviews else "-",
            "✓" if p.prime else "",
        )

    console.print(table)

    if result.ai_summary:
        console.print(f"\n[bold yellow]🤖 AI:[/bold yellow] {result.ai_summary}\n")

    with console.status("[bold]Generando HTML...[/bold]"):
        html_path = generate_report(result, montage_path=montage_path)

    console.print(f"\n[green]✓ HTML salvato:[/green] {html_path}")
    console.print(f"[dim]{q.status_line()}[/dim]")

    if not no_open:
        _open_browser(html_path)


if __name__ == "__main__":
    main()
