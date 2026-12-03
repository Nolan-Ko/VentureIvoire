"""Téléchargement HTTP minimal, avec erreurs ramenées à des catégories grossières.

Les messages d'erreur ne contiennent jamais l'URL complète, de jeton ni de chemin
interne : ils sont publiés tels quels dans la page « Statut des données ».
"""

import socket
import urllib.error
import urllib.request

MAX_BYTES = 5_000_000


class FetchError(Exception):
    def __init__(self, category):
        super().__init__(category)
        self.category = category


def fetch(url, user_agent, timeout=20):
    if not str(url).lower().startswith(("https://", "http://")):
        raise FetchError("URL invalide")
    request = urllib.request.Request(
        url, headers={"User-Agent": user_agent, "Accept": "*/*"}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = response.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as error:
        raise FetchError("HTTP %d" % error.code) from None
    except urllib.error.URLError as error:
        if isinstance(error.reason, (socket.timeout, TimeoutError)):
            raise FetchError("Délai dépassé") from None
        raise FetchError("Connexion impossible") from None
    except (socket.timeout, TimeoutError):
        raise FetchError("Délai dépassé") from None
    except OSError:
        raise FetchError("Connexion impossible") from None
    if len(data) > MAX_BYTES:
        raise FetchError("Réponse trop volumineuse")
    return data
