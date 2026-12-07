import re
import unicodedata

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


class DarjaProposalClustererSkill:
    ALIASES = {
        "installation": "install",
        "installer": "install",
        "ajouter": "install",
        "nzidou": "install",
        "نزيدو": "install",

        "eclairage": "lighting",
        "lampadaire": "lighting",
        "lampadaires": "lighting",
        "dhaw": "lighting",
        "ضو": "lighting",
        "الضو": "lighting",
        "انارة": "lighting",

        "quartier": "neighborhood",
        "houma": "neighborhood",
        "حومة": "neighborhood",
        "الحومة": "neighborhood",

        "reparation": "repair",
        "reparer": "repair",
        "nsal7ou": "repair",
        "نصلحو": "repair",

        "route": "road",
        "routes": "road",
        "rue": "road",
        "tri9": "road",
        "طريق": "road",
        "الطريق": "road",
    }

    STOP_WORDS = {
        "de", "du", "des", "d", "le", "la", "les",
        "un", "une", "dans", "notre", "pour", "et",
        "en", "au", "aux", "public", "publique",
        "nhebou", "fi", "fil", "نحبو", "في",
    }

    @classmethod
    def normalize(cls, text):
        text = unicodedata.normalize("NFKD", text.casefold())

        text = "".join(
            character
            for character in text
            if not unicodedata.combining(character)
        )

        text = text.replace("ـ", "")

        tokens = re.findall(
            r"[^\W_]+",
            text,
            flags=re.UNICODE,
        )

        return " ".join(
            cls.ALIASES.get(token, token)
            for token in tokens
            if token not in cls.STOP_WORDS
        )

    def execute(self, source, candidates, threshold=0.60):
        if not 0 < threshold <= 1:
            raise ValueError(
                "Le seuil doit être supérieur à 0 "
                "et inférieur ou égal à 1."
            )

        result = {
            "proposal_id": source["id"],
            "method": "TFIDF_DARJA_LEXICON",
            "threshold": threshold,
            "requires_human_review": True,
            "matches": [],
        }

        source_text = self.normalize(source["title"])

        if not source_text:
            return result

        selected = []
        texts = [source_text]
        seen = {source["id"]}

        for candidate in candidates:
            if candidate["municipality_id"] != source["municipality_id"]:
                continue

            if candidate["id"] in seen:
                continue

            text = self.normalize(candidate["title"])

            if not text:
                continue

            seen.add(candidate["id"])
            selected.append(candidate)
            texts.append(text)

        if not selected:
            return result

        vectorizer = TfidfVectorizer(
            analyzer="char_wb",
            ngram_range=(3, 5),
        )

        vectors = vectorizer.fit_transform(texts)

        scores = cosine_similarity(
            vectors[0:1],
            vectors[1:],
        ).ravel()

        for candidate, score in zip(selected, scores):
            if score >= threshold:
                result["matches"].append({
                    "proposal_id": candidate["id"],
                    "title": candidate["title"],
                    "location_description": candidate.get(
                        "location_description", ""
                    ),
                    "similarity_score": round(float(score), 3),
                })

        result["matches"].sort(
            key=lambda item: (
                -item["similarity_score"],
                item["proposal_id"],
            )
        )

        return result