"""hearthside: the server of a voice companion at home (README.md). The house it runs in gives what it needs of the machine
through the ports of companion_ports.py."""
import os

__version__ = "0.4.34"

_HERE = os.path.dirname(os.path.abspath(__file__))
# the folders of the repository that the package carries inside it (pyproject.toml: package-dir)
_CHECKOUT = {"contract": "contract", "eval_scripts": os.path.join("examples", "house", "talk-eval")}


def data_dir(name):
    """contract or eval_scripts: the folder inside the package when it is installed, the repository's own when it runs from a
    checkout (server/hearthside/, or an editable install)."""
    d = os.path.join(_HERE, name)
    return d if os.path.isdir(d) else os.path.join(os.path.dirname(os.path.dirname(_HERE)), _CHECKOUT[name])


CONTRACT = os.path.join(data_dir("contract"), "hearthside-api-v1.json")  # the API v1 the server and the clients keep to
