"""Common interface of the display back ends.

The back end is DdcDisplay (external monitor over DDC/CI): ddc.py on Windows, ddc_linux.py on Linux.
The controller and the interface only use this interface.
"""

class DisplayError(Exception):
    """A command could not be sent to the display, or a value could not be read."""


class Display:
    name = ""          # short name shown to the user
    features = ()      # supported setting keys (controls.CODES); "brightness" is required
    caps = None        # result of parse_capabilities() (the controller reads it when connecting)

    def probe(self):
        """Does the display answer commands? DisplayError if not."""
        self.read("brightness")

    def read(self, feature):
        """Returns (current, maximum); DisplayError on failure."""
        raise NotImplementedError

    def write(self, feature, value):
        """Applies the value; DisplayError on failure."""
        raise NotImplementedError

    def capabilities(self):
        """The monitor's MCCS capabilities string (e.g. "(prot(monitor)...vcp(10 12 60(0F 11 12))...)") or None."""
        return None

    def close(self):
        pass


def parse_capabilities(text):
    """The vcp(...) part of a capabilities string -> {code: (allowed values) | None}; None if unreadable.

    Example: "vcp(10 12 14(04 05) 60(0F 11 12))" -> {0x10: None, 0x12: None, 0x14: (4, 5), 0x60: (15, 17, 18)}.
    Some monitors write codes without spaces ("87AC"); hex numbers are read two digits at a time.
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
                break                                  # end of vcp(...)
            depth -= 1
            if depth == 0 and current is not None:
                codes[current] = tuple(values)
    return codes or None
