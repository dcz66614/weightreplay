"""Generate self-contained UI evidence from the frozen replay fixtures."""

from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

from weightreplay.io import replay_files
from weightreplay.io.exports import write_report_html
from weightreplay.io.targets_json import load_run_config_json
from weightreplay.ui.charts import equity_curve, three_track_weights, turnover_cost_chart

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "evidence" / "screenshots"
PRESETS = ("WR-B-drift", "WR-D-cash-constraint")


class ResourceCheck(HTMLParser):
    """Check HTML attributes without treating inline JavaScript as markup."""

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if value and (name == "src" or (tag == "link" and name == "href")):
                url = urlsplit(value)
                if url.scheme in {"http", "https"} or url.netloc:
                    raise ValueError(f"External resource in <{tag}>: {name}={value!r}")


def main() -> None:
    index = [
        "# T010 UI evidence",
        "",
        "These offline substitutes contain the same Plotly figures and HTML report as the result",
        "screen. Each figure embeds Plotly.js and can be opened without a network connection.",
        "Live-browser screenshots on this VM are **NOT_TESTED**.",
    ]
    for name in PRESETS:
        preset = ROOT / "fixtures" / name
        config = load_run_config_json(preset / "config.json")
        result = replay_files(preset / "prices.csv", preset / "targets.json", config)
        folder = OUTPUT / name
        folder.mkdir(parents=True, exist_ok=True)
        figures = {
            "Equity and drawdown": ("equity.html", equity_curve(result)),
            "Normalized equity and drawdown": (
                "equity-normalized.html",
                equity_curve(result, normalized=True),
            ),
            "Target weights": ("target.html", three_track_weights(result, "target")),
            "Executed weights": ("executed.html", three_track_weights(result, "executed")),
            "Drifted weights": ("drifted.html", three_track_weights(result, "drifted")),
            "Turnover and costs": ("turnover-cost.html", turnover_cost_chart(result)),
        }
        index.extend(("", f"## {name}", ""))
        for label, (filename, figure) in figures.items():
            figure.write_html(
                folder / filename,
                include_plotlyjs="inline",
                include_mathjax=False,
                auto_open=False,
                div_id=f"{name}-{Path(filename).stem}",
            )
            index.append(f"- [{label}]({name}/{filename})")

        write_report_html(result, folder / "report.html")
        index.append(f"- [Report with divergence details and audit tables]({name}/report.html)")
        for path in sorted(folder.glob("*.html")):
            try:
                parser = ResourceCheck()
                parser.feed(path.read_text(encoding="utf-8"))
                parser.close()
            except ValueError as exc:
                raise ValueError(f"{path.relative_to(ROOT)}: {exc}") from exc

    (OUTPUT / "README.md").write_text("\n".join(index) + "\n", encoding="utf-8")
    print(f"Generated offline UI evidence in {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
