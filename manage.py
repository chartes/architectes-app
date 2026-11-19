import sys

from config import ENV_NAMES, load_environment

DEFAULT_CONFIG = "dev"


def config_from_argv(argv):
    """Read the --config option before click parses the command line."""
    for i, arg in enumerate(argv):
        if arg == "--config" and i + 1 < len(argv):
            return argv[i + 1]
        if arg.startswith("--config="):
            return arg.split("=", 1)[1]
    return DEFAULT_CONFIG


# The database engine is built from the settings when the app is imported:
# the .env file of the selected config must be loaded before importing cli.
config_name = config_from_argv(sys.argv[1:])
if config_name in ENV_NAMES:
    load_environment(config_name)
# (an unknown config name is reported by click)

from cli import make_cli  # noqa: E402

cli = make_cli()

if __name__ == '__main__':
    cli()
