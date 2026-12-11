"""Ekran arka uçlarının ortak arayüzü.

Şu an tek arka uç var: ddc.DdcDisplay (harici monitör, DDC/CI).
Laptop paneli (WMI) ileride bu sınıftan türeyen ikinci bir arka uç olarak eklenebilir;
controller ve arayüz sadece bu arayüzü kullanır.
"""

class DisplayError(Exception):
    """Ekrana komut gönderilemedi / değer okunamadı."""


class Display:
    name = ""          # kullanıcıya gösterilecek kısa ad
    features = ()      # desteklenen ayar anahtarları (controls.CODES); "brightness" zorunlu
    caps = None        # parse_capabilities() sonucu (controller bağlanırken okur)

    def probe(self):
        """Ekran komutlara cevap veriyor mu? Vermiyorsa DisplayError."""
        self.read("brightness")

    def read(self, feature):
        """(mevcut, maksimum) döndürür; başarısızsa DisplayError."""
        raise NotImplementedError

    def write(self, feature, value):
        """Değeri uygular; başarısızsa DisplayError."""
        raise NotImplementedError

    def capabilities(self):
        """Monitörün MCCS yetenek dizesi (ör. "(prot(monitor)...vcp(10 12 60(0F 11 12))...)") ya da None."""
        return None

    def close(self):
        pass


def parse_capabilities(text):
    """Yetenek dizesindeki vcp(...) bölümü -> {kod: (izin verilen değerler) | None}; okunamazsa None.

    Örnek: "vcp(10 12 14(04 05) 60(0F 11 12))" -> {0x10: None, 0x12: None, 0x14: (4, 5), 0x60: (15, 17, 18)}.
    Bazı monitörler kodları boşluksuz yazar ("87AC"); onaltılık sayılar ikişer basamak okunur.
    """
    if not text:
        return None
    start = text.find("vcp(")
    if start < 0:
        return None
    codes, depth, current, values, token = {}, 0, None, [], ""
    for char in text[start + 4:]:
        if char in "0123456789ABCDEFabcdef":
            token += char
            if len(token) == 2:
                if depth == 0:
                    current = int(token, 16)
                    codes[current] = None
                else:
                    values.append(int(token, 16))
                token = ""
            continue
        token = ""
        if char == "(":
            depth += 1
            values = []
        elif char == ")":
            if depth == 0:
                break                                  # vcp(...) bitti
            depth -= 1
            if depth == 0 and current is not None:
                codes[current] = tuple(values)
    return codes or None
