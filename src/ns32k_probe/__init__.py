"""ns32k-probe: tests that record how an NS32016 behaves under Acorn's Pandora."""

__version__ = "0.1.0"


def main() -> None:
    from ns32k_probe.cli import main as cli_main
    cli_main()
