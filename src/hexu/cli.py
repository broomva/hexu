"""hexu CLI entry point (Click)."""

from __future__ import annotations

import json
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import click
from rich.console import Console
from rich.table import Table

from hexu.config import Settings, get_settings
from hexu.feed.publisher import FeedPublisher
from hexu.pipelines import run_daily_briefing, run_topic_exploration

console = Console()


@click.group()
@click.version_option()
def cli() -> None:
    """hexu — self-hosted daily AI podcast briefing."""


@cli.command()
@click.option("--skip-sources", is_flag=True, help="Skip Gmail/Calendar/RSS fetchers")
def brief(skip_sources: bool) -> None:
    """Run the daily briefing pipeline end-to-end."""
    config = get_settings()
    result = run_daily_briefing(config, console=console, skip_sources=skip_sources)
    console.print_json(result.model_dump_json(indent=2))


@cli.command()
@click.argument("topic")
def explore(topic: str) -> None:
    """Generate an on-demand topic exploration episode."""
    config = get_settings()
    result = run_topic_exploration(topic, config, console=console)
    console.print_json(result.model_dump_json(indent=2))


@cli.command()
@click.option("--host", default="0.0.0.0", show_default=True)
@click.option("--port", default=8080, show_default=True, type=int)
def serve(host: str, port: int) -> None:
    """Serve ``output/`` over HTTP so podcast clients can subscribe."""
    config = get_settings()
    directory = str(config.output_dir)

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=directory, **kwargs)

    httpd = ThreadingHTTPServer((host, port), Handler)
    console.log(f"Serving {directory} on http://{host}:{port}")
    console.log(f"Feed URL: http://{host}:{port}/feed.xml")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        console.log("Shutting down...")
        httpd.shutdown()


@cli.command(name="feed-url")
def feed_url_cmd() -> None:
    """Print the subscription URL of the published feed."""
    config = get_settings()
    base = config.feed_base_url.rstrip("/")
    click.echo(f"{base}/feed.xml")


@cli.command(name="setup-oauth")
def setup_oauth_cmd() -> None:
    """Run the Google OAuth wizard (Gmail + Calendar)."""
    script_path = Path(__file__).resolve().parents[2] / "scripts" / "setup-oauth.py"
    if not script_path.exists():
        click.echo(f"OAuth wizard script not found at {script_path}", err=True)
        sys.exit(1)
    import subprocess

    sys.exit(subprocess.call([sys.executable, str(script_path)]))


@cli.command()
def status() -> None:
    """Show effective config + last published episode."""
    config = get_settings()
    table = Table(title="hexu status", show_header=True, header_style="bold cyan")
    table.add_column("setting")
    table.add_column("value")
    table.add_row("llm_model", config.llm_model)
    table.add_row("tts_provider", config.tts_provider)
    table.add_row("storage_backend", config.storage_backend)
    table.add_row("output_dir", str(config.output_dir))
    table.add_row("feed_base_url", config.feed_base_url)
    table.add_row("gmail_lookback_hours", str(config.gmail_lookback_hours))
    table.add_row("calendar_lookahead_hours", str(config.calendar_lookahead_hours))
    table.add_row("rss_feeds (count)", str(len(config.rss_feeds)))
    console.print(table)

    publisher = FeedPublisher(config)
    if publisher.manifest_path.exists():
        episodes = json.loads(publisher.manifest_path.read_text(encoding="utf-8"))
        if episodes:
            last = episodes[0]
            console.print(
                f"\n[bold green]Last episode[/]: {last['id']} — {last['title']}"
                f" ({last['duration_seconds']}s)"
            )
            return
    console.print("\n[dim]No published episodes yet.[/]")


if __name__ == "__main__":
    cli()
