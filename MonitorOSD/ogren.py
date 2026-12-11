"""Canlı öğrenme aracı: monitör menüsündeki bir ayarın hangi DDC/CI (VCP) koduna denk geldiğini bulur.

Monitöre hiçbir şey YAZMAZ, sadece okur. Araç monitörü sürekli tarar; sen ayarı joystick ile
değiştirdikçe hangi kodun oynadığını kendisi görür. Senin yaptığın: söylenen ayarı menüde değiştirmek
ve (gerekirse) son hali / menüde görünen sayıyı bir tıkla bildirmek.

Çalıştırma: python ogren.py  (ya da tray menüsü > "Monitör ayarlarını öğren…")
Sonuç: ogrenilen.json (her ayardan sonra kaydedilir). Panel bu dosyayı okur.
"""

import ctypes
import json
import os
import sys
import threading
import time
import tkinter as tk
from ctypes import wintypes

import controls
from display import DisplayError

if sys.platform == "win32":
    import ddc
else:
    import ddc_linux as ddc

# İzlenen kodlar: üreticiye özel (E1-FF) + ekran modu (DC) + birkaç standart koddaki yan etkiler.
WATCH = [0xDC, 0x6C, 0x6E, 0x70, 0xB6, 0xCA] + [c for c in range(0xE1, 0x100) if c != 0xEC and c != 0xFC]

BG, PANEL, SURFACE = "#111214", "#17181B", "#1F2125"
TEXT, MUTED, FAINT, AMBER, GREEN, RED = "#ECECEA", "#8B8F96", "#5A5E65", "#FFA53B", "#63D08B", "#F26D6D"
FONT, BOLD, BIG, SMALL = ("Segoe UI", 10), ("Segoe UI Semibold", 11), ("Segoe UI Semibold", 15), ("Segoe UI", 9)
if sys.platform != "win32":
    FONT, BOLD, BIG, SMALL = ("Ubuntu", 10), ("Ubuntu", 11, "bold"), ("Ubuntu", 15, "bold"), ("Ubuntu", 9)

KIND_TEXT = {
    "toggle": "Joystick ile bu ayarı bir kez kapat-aç (ya da aç-kapat). İstediğin halde bırak, "
              "sonra aşağıdan son halini seç.",
    "numeric": "Joystick ile değeri birkaç kademe değiştir. İstediğin değerde bırak, menüde görünen "
               "sayıyı aşağıya yaz ve Kaydet'e bas.",
    "options": "Önce listedeki İLK seçeneğe getir, sonra sırayla SONUNCUYA kadar tek tek ilerle; her "
               "seçenekte yeşil kutuda yeni değer görünene kadar (~3 sn) bekle. "
               "Aşağıdaki kutuda seçeneklerin adları menüdeki sırayla virgülle yazılı olmalı "
               "(bilinmeyenleri menüde gördüğün gibi düzelt). Sonra Kaydet'e bas.",
}


def read_all(handle, codes):
    """{kod (onaltılık yazı): (değer, en yüksek)}; okunamayan kodlar atlanır."""
    values = {}
    if sys.platform != "win32":               # Linux: handle = ddc_linux.DdcDisplay
        for code in codes:
            try:
                values["%02X" % code] = handle.read_code(code)
            except DisplayError:
                pass
        return values
    vtype, cur, top = ctypes.c_int(), wintypes.DWORD(), wintypes.DWORD()
    for code in codes:
        for _ in range(3):
            if ddc.dxva2.GetVCPFeatureAndVCPFeatureReply(
                    handle, code, ctypes.byref(vtype), ctypes.byref(cur), ctypes.byref(top)):
                values["%02X" % code] = (cur.value, top.value)
                break
            time.sleep(0.03)
    return values


class Watcher(threading.Thread):
    """Arka planda kodları tarar; her farklı durumu (kod -> değer) sırayla kaydeder."""

    def __init__(self, handle):
        super().__init__(daemon=True)
        self.handle = handle
        self.lock = threading.Lock()
        self.states = []            # [{kod: değer}] — art arda aynı olanlar tek sayılır
        self.tops = {}
        self.sweeps = 0
        self.alive = True

    def reset(self):
        with self.lock:
            self.states = self.states[-1:]

    def snapshot(self):
        with self.lock:
            return [dict(s) for s in self.states], self.sweeps

    def run(self):
        while self.alive:
            reading = read_all(self.handle, WATCH)
            if len(reading) < len(WATCH) // 2:          # monitör o an cevap vermedi
                time.sleep(0.3)
                continue
            current = {code: pair[0] for code, pair in reading.items()}
            with self.lock:
                self.tops.update({code: pair[1] for code, pair in reading.items()})
                self.sweeps += 1
                if not self.states:
                    self.states.append(current)
                else:
                    last = self.states[-1]
                    merged = dict(last, **current)
                    if merged != last:
                        self.states.append(merged)


def changes(states):
    """Durumlar arasında değeri değişen kodlar: {kod: [sırayla görülen değerler (ardışık tekrarsız)]}"""
    result = {}
    for code in sorted({c for s in states for c in s}):
        seq = []
        for state in states:
            value = state.get(code)
            if value is not None and (not seq or seq[-1] != value):
                seq.append(value)
        if len(set(seq)) > 1:
            result[code] = seq
    return result


class Learner:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("MonitorOSD – ayar öğrenme")
        self.root.configure(bg=BG)
        self.root.attributes("-topmost", True)
        self.data = {"baseline": {}, "features": {}}
        if os.path.exists(controls.LEARNED_FILE):
            with open(controls.LEARNED_FILE, encoding="utf-8") as fh:
                self.data = json.load(fh)
        self.data.setdefault("features", {})
        self.items = []                   # bağlanınca: monitör modelinin menü listesi (models.py)
        self.index = 0
        self.display = None
        self.watcher = None
        self._build()
        self._connect()
        self._first_open()
        self.root.protocol("WM_DELETE_WINDOW", self._close)
        self.root.after(300, self._tick)

    # ---- arayüz ------------------------------------------------------------------
    def _build(self):
        root = self.root
        main = tk.Frame(root, bg=BG)
        main.pack(fill="both", expand=True, padx=18, pady=16)
        left = tk.Frame(main, bg=BG)
        left.pack(side="left", fill="y")
        self.listbox = tk.Listbox(left, width=34, height=29, bg=PANEL, fg=TEXT, font=FONT, bd=0,
                                  highlightthickness=0, selectbackground="#3A2A14", selectforeground=AMBER,
                                  activestyle="none", exportselection=False)
        self.listbox.pack(fill="y", expand=True)
        self.listbox.bind("<<ListboxSelect>>", lambda e: self._pick())

        right = tk.Frame(main, bg=BG, width=520)
        right.pack(side="left", fill="both", expand=True, padx=(18, 0))
        self.where = tk.Label(right, bg=BG, fg=FAINT, font=SMALL, anchor="w")
        self.where.pack(fill="x")
        self.title = tk.Label(right, bg=BG, fg=TEXT, font=BIG, anchor="w")
        self.title.pack(fill="x", pady=(2, 6))
        self.hint = tk.Label(right, bg=BG, fg=MUTED, font=FONT, anchor="w", justify="left", wraplength=500)
        self.hint.pack(fill="x")

        self.live = tk.Label(right, bg=SURFACE, fg=AMBER, font=BOLD, anchor="w", justify="left",
                             wraplength=480, padx=12, pady=10)
        self.live.pack(fill="x", pady=(14, 12))

        self.form = tk.Frame(right, bg=BG)
        self.form.pack(fill="x")
        self.result = tk.Label(right, bg=BG, fg=GREEN, font=FONT, anchor="w", justify="left", wraplength=500)
        self.result.pack(fill="x", pady=(12, 0))

        bottom = tk.Frame(right, bg=BG)
        bottom.pack(side="bottom", fill="x")
        self._button(bottom, "Bu ayar menümde yok", self._absent).pack(side="left")
        self._button(bottom, "Bu ayarı baştan al", self._restart).pack(side="left", padx=(6, 0))
        self._button(bottom, "Sonraki ›", self._next).pack(side="right")
        self.footer = tk.Label(root, bg=BG, fg=FAINT, font=SMALL, anchor="w")
        self.footer.pack(fill="x", padx=18, pady=(0, 12))

    @staticmethod
    def _button(parent, text, command, accent=False):
        return tk.Button(parent, text=text, command=command, bg="#3A2A14" if accent else "#272A2F",
                         fg=AMBER if accent else TEXT, font=SMALL, bd=0, activebackground="#3A2A14",
                         activeforeground=AMBER, padx=12, pady=6, cursor="hand2")

    def _status(self, name):
        item = self.data["features"].get(name, {})
        if item.get("absent"):
            return "–  ", FAINT
        records = item.get("records", [])
        if not records:
            return "    ", TEXT
        code, problem = controls.resolve(records)
        return ("✓  ", GREEN) if code else ("?  ", RED)

    def _refresh_list(self):
        self.listbox.delete(0, "end")
        done = 0
        for i, (group, name, kind, where, options) in enumerate(self.items):
            mark, color = self._status(name)
            done += mark.strip() == "✓"
            self.listbox.insert("end", "%s%s › %s" % (mark, group, name))
            self.listbox.itemconfig(i, fg=color, selectforeground=color)
        self.listbox.selection_clear(0, "end")
        self.listbox.selection_set(self.index)
        self.listbox.see(self.index)
        self.footer.configure(text="%d / %d ayar bulundu   ·   ✓ bulundu   ? belirsiz   – menüde yok   ·   %s"
                              % (done, len(self.items), controls.LEARNED_FILE))

    def _pick(self):
        selection = self.listbox.curselection()
        if selection:
            self.index = selection[0]
            self._show()

    def _first_open(self):
        if not self.items:                # monitör yok ya da menüsü bilinmiyor (_connect yazdı)
            return
        # İlk henüz öğrenilmemiş ayardan başla.
        for i, entry in enumerate(self.items):
            if self._status(entry[1])[0].strip() == "":
                self.index = i
                break
        self._show()

    def _show(self):
        group, name, kind, where, options = self.items[self.index]
        self.where.configure(text="Monitör menüsünde:  " + where)
        self.title.configure(text=name)
        self.hint.configure(text=KIND_TEXT[kind])
        self.result.configure(text="")
        for child in self.form.winfo_children():
            child.destroy()
        if kind == "toggle":
            tk.Label(self.form, text="Bıraktığın son hali:", bg=BG, fg=MUTED, font=SMALL).pack(anchor="w")
            row = tk.Frame(self.form, bg=BG)
            row.pack(anchor="w", pady=(4, 0))
            self._button(row, "Son hali AÇIK (ON)", lambda: self._save_toggle("ON"), True).pack(side="left")
            self._button(row, "Son hali KAPALI (OFF)", lambda: self._save_toggle("OFF"), True).pack(
                side="left", padx=(6, 0))
        else:
            text = "Menüde şu an görünen sayı:" if kind == "numeric" else "Seçenekler (menüdeki sırayla):"
            tk.Label(self.form, text=text, bg=BG, fg=MUTED, font=SMALL).pack(anchor="w")
            row = tk.Frame(self.form, bg=BG)
            row.pack(fill="x", pady=(4, 0))
            self.entry = tk.Entry(row, bg=SURFACE, fg=TEXT, insertbackground=TEXT, font=FONT, bd=0)
            self.entry.pack(side="left", fill="x", expand=True, ipady=6)
            if kind == "options" and options:
                self.entry.insert(0, ", ".join(options))
            self.entry.bind("<Return>", lambda e: self._save())
            self._button(row, "Kaydet", self._save, True).pack(side="left", padx=(6, 0))
        self._refresh_list()
        if self.watcher:
            self.watcher.reset()

    # ---- canlı izleme ---------------------------------------------------------------
    def _connect(self):
        for display in ddc.find_displays():
            if self.display is None:
                try:
                    display.probe()
                    self.display = display
                    continue
                except DisplayError:
                    pass
            display.close()
        if self.display is None:
            self.live.configure(text="Monitör bulunamadı (DDC/CI). Aracı kapatıp tekrar aç.", fg=RED)
            return
        name = self.display.name
        controls.set_monitor(name, None)
        self.items = [list(entry) for entry in controls.osd_menu()]
        if not self.items:
            self.live.configure(text="Bu monitörün (%s) menü listesi bilinmiyor; models.py'de \"osd_menu\" "
                                     "olarak eklenmeli." % name, fg=RED)
            return
        if self.data.get("model", name) != name:      # dosya başka bir monitörde öğrenilmiş: baştan
            self.data = {"baseline": {}, "features": {}}
        self.data["model"] = name
        self.watcher = Watcher(self.display._handle)
        self.watcher.start()

    def _tick(self):
        self.root.after(250, self._tick)
        if not self.watcher:
            return
        states, sweeps = self.watcher.snapshot()
        if sweeps == 0:
            self.live.configure(text="Monitör okunuyor…", fg=AMBER)
            return
        found = changes(states)
        if not found:
            self.live.configure(text="İzleniyor… Şimdi ayarı monitörün menüsünde değiştir.", fg=AMBER)
            return
        parts = ["0x%s: %s" % (code, " → ".join(str(v) for v in seq[-8:])) for code, seq in found.items()]
        self.live.configure(text="Değişen kod(lar):\n" + "\n".join(parts), fg=GREEN)

    # ---- kaydetme ------------------------------------------------------------------
    def _primary(self, states):
        """Bu ayarın kodu: en çok farklı değer alan kod. Eşitlik varsa (None, açıklama)."""
        found = changes(states)
        if not found:
            return None, "Hiçbir kod değişmedi. Ayarı menüde gerçekten değiştirdiysen bu ayar DDC/CI'da yok."
        ranked = sorted(found.items(), key=lambda kv: -len(set(kv[1])))
        if len(ranked) > 1 and len(set(ranked[0][1])) == len(set(ranked[1][1])):
            return None, ("Birden fazla kod aynı şekilde değişti (%s). Baştan alıp ayarı biraz daha "
                          "değiştir." % ", ".join("0x" + c for c, s in ranked[:3]))
        return ranked[0][0], None

    def _store(self, name, group, code, labelled, note):
        """labelled: [(etiket, değer)] -> kayıtlar; her kayıt o değerin görüldüğü son durum."""
        states, _ = self.watcher.snapshot()
        records = []
        for label, value in labelled:
            state = next((s for s in reversed(states) if s.get(code) == value), {code: value})
            records.append({"label": label, "values": state})
        item = {"group": group, "records": records, "code": code,
                "max": self.watcher.tops.get(code), "learned": time.strftime("%Y-%m-%d %H:%M")}
        self.data["features"][name] = item
        self._write()
        found, problem = controls.resolve(records)
        if found:
            self.result.configure(text="✓ %s → 0x%s kaydedildi. %s" % (name, found, note), fg=GREEN)
        else:
            self.result.configure(text="Kaydedildi ama kod ayırt edilemedi; baştan alıp tekrar dene.", fg=RED)
        self._refresh_list()

    def _save_toggle(self, final_label):
        group, name, kind, where, options = self.items[self.index]
        states, _ = self.watcher.snapshot()
        code, problem = self._primary(states)
        if not code:
            self.result.configure(text=problem, fg=RED)
            return
        seq = changes(states)[code]
        final = seq[-1]
        others = [v for v in seq if v != final]
        if len(set(seq)) != 2:
            self.result.configure(text="0x%s ikiden fazla değer aldı (%s); bu bir aç/kapa ayarı gibi değil."
                                  % (code, seq), fg=RED)
            return
        other_label = "OFF" if final_label == "ON" else "ON"
        self._store(name, group, code, [(final_label, final), (other_label, others[-1])],
                    "%s = %d, %s = %d." % (final_label, final, other_label, others[-1]))

    def _save(self):
        group, name, kind, where, options = self.items[self.index]
        states, _ = self.watcher.snapshot()
        code, problem = self._primary(states)
        if not code:
            self.result.configure(text=problem, fg=RED)
            return
        seq = changes(states)[code]
        text = self.entry.get().strip()
        if kind == "numeric":
            if not text.isdigit():
                self.result.configure(text="Menüde görünen sayıyı yaz (ör. 12).", fg=RED)
                return
            if int(text) != seq[-1]:
                self.result.configure(text="Menüdeki sayı (%s) ile monitörün bildirdiği değer (%d) aynı değil; "
                                           "yazdığın sayıyı kontrol et." % (text, seq[-1]), fg=RED)
                return
            labelled = [(str(v), v) for v in dict.fromkeys(seq)]
            self._store(name, group, code, labelled, "Menüdeki sayı = kod değeri (doğrulandı).")
            return
        labels = [part.strip() for part in text.split(",") if part.strip()]
        if len(labels) < 2:
            self.result.configure(text="Seçeneklerin adlarını menüdeki sırayla virgülle yaz.", fg=RED)
            return
        tail = seq[-len(labels):]
        if len(tail) != len(labels) or len(set(tail)) != len(labels):
            self.result.configure(text="%d seçenek yazdın ama monitörde sırayla %d farklı değer görüldü (%s). "
                                       "Baştan al: ilk seçeneğe getir, sonra tek tek sonuncuya ilerle."
                                  % (len(labels), len(set(seq)), seq), fg=RED)
            return
        self._store(name, group, code, list(zip(labels, tail)),
                    ", ".join("%s=%d" % pair for pair in zip(labels, tail)))

    def _absent(self):
        group, name, kind, where, options = self.items[self.index]
        self.data["features"][name] = {"group": group, "absent": True, "records": []}
        self._write()
        self._next()

    def _restart(self):
        self.watcher and self.watcher.reset()
        self.result.configure(text="")

    def _next(self):
        self.index = (self.index + 1) % len(self.items)
        self._show()

    def _write(self):
        with open(controls.LEARNED_FILE, "w", encoding="utf-8") as fh:
            json.dump(self.data, fh, ensure_ascii=False, indent=1)

    def _close(self):
        if self.watcher:
            self.watcher.alive = False
        self.root.destroy()


if __name__ == "__main__":
    Learner().root.mainloop()
