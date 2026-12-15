"""Titulares de prueba (inventados) para ajustar y vigilar la agrupación por sucesos.

EVENTS: cada lista son titulares del MISMO suceso contados por medios distintos.
NEAR_MISSES: titulares de sucesos DIFERENTES pero muy parecidos en tema/estructura (no deben unirse).
background(): corpus de fondo pseudoaleatorio para que los pesos TF-IDF se parezcan a los de un día real.
"""

import random

EVENTS = {
    "drones-kyiv-en": [
        "Russia launches largest drone attack on Kyiv in weeks, officials say",
        "Kyiv hit by massive overnight Russian drone strike, officials say",
        "Massive Russian drone barrage hits Kyiv, with several injured",
        "Russian drones pound Kyiv overnight in one of the largest attacks of the autumn",
    ],
    "bce-es": [
        "El BCE mantiene los tipos de interés en el 2,15 % y avisa de que la inflación seguirá bajo control",
        "El Banco Central Europeo deja los tipos sin cambios en el 2,15 %",
        "Lagarde confirma que el BCE no tocará los tipos de interés: se mantienen en el 2,15 %",
    ],
    "clasico-es": [
        "El Real Madrid gana 2-1 al Barcelona en el clásico con un gol en el descuento",
        "Clásico de infarto: el Madrid se impone al Barça 2-1 en el último minuto",
        "Gol en el descuento y victoria del Real Madrid en el clásico ante el Barcelona (2-1)",
    ],
    "fed-en": [
        "Federal Reserve holds interest rates steady as inflation cools",
        "Fed leaves rates unchanged, says inflation is easing",
        "US Federal Reserve keeps interest rates on hold, citing cooling inflation",
    ],
    "quake-japan-en": [
        "Magnitude 6.4 earthquake strikes off the coast of Japan, no tsunami warning issued",
        "Strong 6.4 quake hits Japan's coast; authorities say no tsunami threat",
        "Japan earthquake: 6.4 magnitude tremor felt in Tokyo, tsunami warning not issued",
    ],
    "incendio-cuenca-es": [
        "Un incendio forestal obliga a evacuar a tres pueblos de Cuenca",
        "Incendio en la provincia de Cuenca: evacuados tres pueblos por el avance de las llamas",
        "Las llamas en Cuenca fuerzan el desalojo de tres localidades",
    ],
    "ai-model-en": [
        "OpenAI launches new model with improved reasoning and lower prices",
        "OpenAI unveils new AI model that reasons better and costs less",
        "New OpenAI model promises stronger reasoning at a lower price",
    ],
    "sncf-fr": [
        "Grève des transports : la SNCF prévoit un trafic très perturbé jeudi",
        "Grève à la SNCF : trafic très perturbé ce jeudi, voici les prévisions",
        "SNCF : un jeudi de grève et des prévisions de trafic très perturbées",
    ],
    "haushalt-de": [
        "Bundestag beschließt Haushalt 2027 nach langer Debatte",
        "Haushalt 2027: Bundestag stimmt nach intensiver Debatte zu",
        "Nach langer Debatte verabschiedet der Bundestag den Haushalt für 2027",
    ],
}

NEAR_MISSES = [
    "El Banco de España prevé que el PIB crezca un 2,4 % en 2027",
    "La Fed baja los tipos de interés un cuarto de punto",
    "El Atlético de Madrid empata 0-0 con el Sevilla en el Metropolitano",
    "El Barcelona renueva a su entrenador hasta 2029",
    "Bank of England holds interest rates at 4% amid weak growth",
    "Bank of Japan raises interest rates to highest level in 17 years",
    "Magnitude 5.1 earthquake shakes central Italy, no damage reported",
    "Incendio forestal arrasa 2.000 hectáreas en Galicia",
    "Google launches new model with longer context window and lower latency",
    "Anthropic launches new model with improved coding and agent skills",
    "Grève des enseignants : les écoles fermées dans plusieurs académies",
    "Bundesrat lehnt Änderung des Bürgergelds ab",
    "Russia and Ukraine exchange prisoners in latest swap, officials say",
    "Ukraine says air defences shot down dozens of drones overnight over Odesa",
]

_SYL = "ba be bi bo bu ca ce ci co cu da de di do du fa fe fi fo fu ga ge gi go gu la le li lo lu ma me mi mo mu na ne ni no nu pa pe pi po pu ra re ri ro ru sa se si so su ta te ti to tu va ve vi vo vu".split()


def background(n: int = 400, seed: int = 7) -> list[str]:
    rnd = random.Random(seed)
    vocab = ["".join(rnd.choice(_SYL) for _ in range(rnd.randint(2, 4))) for _ in range(2500)]
    # unas cuantas palabras frecuentes de verdad (como en cualquier portada)
    common = ["gobierno", "presidente", "ataque", "tipos", "interés", "inflación", "partido", "policía", "ministro",
              "government", "president", "attack", "rates", "match", "police", "minister", "report", "market"]
    out = []
    for _ in range(n):
        words = [rnd.choice(vocab) for _ in range(8)] + [rnd.choice(common) for _ in range(rnd.randint(0, 2))]
        rnd.shuffle(words)
        out.append(" ".join(words).capitalize())
    return out
