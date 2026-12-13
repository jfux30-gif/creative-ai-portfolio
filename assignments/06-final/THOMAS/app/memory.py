"""Long-term memory: a small JSON file of facts about the user."""
import json
import os
import threading

import config


class Memory:
    def __init__(self, path=config.MEMORY_FILE):
        self.path = path
        self.lock = threading.Lock()
        self.data = {"user_name": None, "title": config.DEFAULT_TITLE or None, "location": None, "facts": []}
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8-sig") as f:      # tolerates files saved by Notepad/PowerShell
                    self.data.update(json.load(f))
            except Exception:
                pass

    def save(self):
        with self.lock:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
            os.replace(tmp, self.path)

    @property
    def title(self):
        """How THOMAS addresses the user: what they asked to be called, else their name, else "friend"."""
        import personal
        return self.data.get("title") or personal.name() or "friend"

    @property
    def has_title(self):
        import personal
        return bool(self.data.get("title") or personal.name())

    @property
    def location(self):
        """The city the user told THOMAS, otherwise the one found automatically (see location.py)."""
        if self.data.get("location"):
            return self.data["location"]
        try:
            import location
            rec = location.detected()
            return rec["place"] if rec else None
        except Exception:
            return None

    @property
    def location_source(self):
        if self.data.get("location"):
            return "he told you"
        try:
            import location
            rec = location.detected()
            return f"found automatically from the {rec['source']}" if rec else None
        except Exception:
            return None

    @property
    def user_name(self):
        import personal                          # the name lives in personal.json, with the rest of who you are
        return personal.name() or None

    def set(self, key, value):
        self.data[key] = value
        self.save()

    def remember(self, fact):
        fact = fact.strip()
        facts = self.data["facts"]
        if fact and fact not in facts:
            facts.append(fact)
            del facts[:-200]
            self.save()

    def forget(self, text):
        before = len(self.data["facts"])
        self.data["facts"] = [f for f in self.data["facts"] if text.lower() not in f.lower()]
        self.save()
        return before - len(self.data["facts"])
