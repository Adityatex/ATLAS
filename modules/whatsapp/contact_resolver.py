from typing import Optional

import jellyfish
from rapidfuzz import fuzz, process

from core.logger import logger


PHONETIC_SUBSTITUTIONS = [
    ("sh", "s"), ("zh", "j"), ("th", "t"), ("dh", "d"),
    ("kh", "k"), ("ph", "f"), ("v", "w"), ("z", "j"),
    ("q", "k"), ("x", "ks"), ("ou", "o"), ("ee", "i"),
]


def _normalize(text: str) -> str:
    text = text.lower().strip()
    for a, b in PHONETIC_SUBSTITUTIONS:
        text = text.replace(a, b)
    return text


class ContactResolver:
    def __init__(self):
        self.contacts: dict[str, dict] = {}
        self.name_index: list[tuple[str, str, str]] = []
        self.phonetic_index: list[tuple[str, str]] = []

    def rebuild(self, contacts: list[dict]):
        self.contacts = {c["id"]: c for c in contacts}
        self.name_index = []
        self.phonetic_index = []

        for cid, c in self.contacts.items():
            names = {n for n in [
                c.get("name"), c.get("pushname"),
                c.get("shortName"), c.get("number"),
            ] if n}
            for name in names:
                norm = _normalize(name)
                self.name_index.append((norm, cid, name))
                meta = jellyfish.metaphone(name)
                self.phonetic_index.append((meta, cid))

        logger.info(f"ContactResolver rebuilt: {len(self.contacts)} contacts, "
                    f"{len(self.name_index)} name variants")

    def resolve_by_number(self, number: str) -> Optional[dict]:
        clean = number.replace("@c.us", "").replace("@g.us", "").replace("@lid", "").replace("+", "").replace(" ", "")
        for cid, c in self.contacts.items():
            c_num = c.get("number", "").replace("+", "").replace(" ", "")
            if c_num == clean or c_num.endswith(clean) or clean.endswith(c_num):
                name = c.get("name") or c.get("pushname") or c.get("shortName") or ""
                if name:
                    return {"status": "found", "contact": c, "matched_on": name}
        return None

    def resolve(self, query: str) -> dict:
        if not query or not self.name_index:
            return {"status": "none"}

        norm_query = _normalize(query)
        query_meta = jellyfish.metaphone(query)
        candidates: dict[str, float] = {}

        # Layer 1: Exact normalized match
        for norm, cid, orig in self.name_index:
            if norm == norm_query:
                return {"status": "found", "contact": self.contacts[cid], "matched_on": orig}

        # Layer 2: Fuzzy on normalized names
        norm_names = [n for n, _, _ in self.name_index]
        if norm_names:
            fuzzy_matches = process.extract(
                norm_query, norm_names, scorer=fuzz.WRatio, limit=5,
            )
            for match, score, idx in fuzzy_matches:
                cid = self.name_index[idx][1]
                candidates[cid] = candidates.get(cid, 0) + score

        # Layer 3: Phonetic (metaphone) match
        phonetic_keys = [m for m, _ in self.phonetic_index]
        if phonetic_keys:
            phone_matches = process.extract(
                query_meta, phonetic_keys, scorer=fuzz.ratio, limit=5,
            )
            for match, score, idx in phone_matches:
                cid = self.phonetic_index[idx][1]
                candidates[cid] = candidates.get(cid, 0) + score * 0.8

        if not candidates:
            return {"status": "none"}

        ranked = sorted(candidates.items(), key=lambda x: x[1], reverse=True)
        best_score = ranked[0][1]
        best_cid = ranked[0][0]

        if best_score >= 120:
            return {"status": "found", "contact": self.contacts[best_cid]}
        elif best_score >= 70:
            alts = [self.contacts[c] for c, _ in ranked[:3]]
            return {"status": "disambiguate", "alternatives": alts}
        else:
            return {"status": "none"}
