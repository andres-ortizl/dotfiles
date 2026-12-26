import argparse
import sys
from pathlib import Path

from atelier.domain.errors import AtelierError
from atelier.usecases.install import install


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="atelier",
        description="The roles of the agents, the same in every harness.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    help = "write the roles where each harness that is here looks for them"
    installer = commands.add_parser("install", help=help, description=help)
    installer.add_argument(
        "agents", type=Path, help="the folder with roles/ and models.toml"
    )
    try:
        for path in install(parser.parse_args().agents.resolve(), Path.home()):
            print(path)
    except (AtelierError, OSError) as error:
        sys.exit(f"atelier: {error}")
