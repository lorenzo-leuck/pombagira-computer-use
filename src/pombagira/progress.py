"""What the installation is doing, read from the lines scripts/setup.sh and uv print, so the window can say it."""

import re
from pathlib import Path

PLAN = re.compile(r"^== plan: (.+)$")
STEP = re.compile(r"^== ([\w-]+): ")
GETTING = re.compile(r"^\s*Downloading (\S+).*\(([\d.]+) ?([KMG])i?B\)")      # uv names only the larger packages
GOT = re.compile(r"^\s*Downloaded (\S+)")
UNIT = {"K": 2 ** 10, "M": 2 ** 20, "G": 2 ** 30}
WEIGHT = {"dexter-server": 45, "speech": 45, "python": 3}      # these two hold PyTorch; the others are quick


def received(path="/proc/net/dev"):
    """Bytes each network card has received. uv does not say how much of a file has arrived."""
    cards = {}
    try:
        for line in Path(path).read_text().splitlines()[2:]:
            name, _, numbers = line.partition(":")
            if name.strip() != "lo":
                cards[name.strip()] = int(numbers.split()[0])
    except (OSError, ValueError, IndexError):
        pass
    return cards


class Progress:
    def __init__(self, network=received):
        self.network = network
        self.plan, self.step = [], ""
        self.begin()
        self.shown = 0.0

    def begin(self):
        self.sizes, self.finished, self.installing = {}, set(), False
        self.before, self.most = self.network(), 0

    def feed(self, line):
        if found := PLAN.match(line):
            self.plan = found[1].split()
        elif found := STEP.match(line):
            self.step = found[1]
            self.begin()
        elif found := GETTING.match(line):
            self.sizes[found[1]] = round(float(found[2]) * UNIT[found[3]])
        elif found := GOT.match(line):
            self.finished.add(found[1])
        elif line.startswith("Prepared "):
            self.installing = True

    @property
    def total(self):
        return sum(self.sizes.values())

    @property
    def got(self):
        """Finished packages, plus what the network brought for the others: an estimate, never past the total."""
        done = sum(size for name, size in self.sizes.items() if name in self.finished)
        if self.installing or done >= self.total:
            return self.total
        now = self.network()
        arrived = max((now[card] - self.before[card] for card in now if card in self.before), default=0)
        self.most = max(self.most, done, min(arrived, round(self.total * 0.99)))
        return self.most

    @property
    def package(self):
        """The largest package still on its way, or None."""
        left = {name: size for name, size in self.sizes.items() if name not in self.finished}
        return max(left, key=left.get) if left and not self.installing else None

    @property
    def fraction(self):
        """Of the whole installation, 0 to 1. Never goes back."""
        weigh = lambda step: WEIGHT.get(step, 1)
        if self.step in self.plan:
            before = sum(weigh(s) for s in self.plan[:self.plan.index(self.step)])
            here = 0.9 * self.got / self.total if self.total else 0.0
            self.shown = max(self.shown, (before + weigh(self.step) * here) / sum(map(weigh, self.plan)))
        elif self.plan and self.step:
            self.shown = 1.0       # what comes after the plan takes a second
        return self.shown
