"""What a typed question may carry to a model, and into the audit log.

The chatbot sends the question the person typed. On the demo that goes to a
hosted model, and a question routinely names a child ("Tell me about Ana
Reyes"), gives a phone number, or pastes an address. Nothing the chatbot needs
to route the question depends on WHICH child, so the names, numbers and
addresses are taken out before the model sees it and put back, server side,
into the arguments the model returns: the model answers
`get_child_summary(name="CHILD")` and the server looks up the child.

The same masked text is what the audit row keeps. The ISA reads those rows (the
unanswered-questions list), and a question that named a child would otherwise
hand them the child's name from a record that is not theirs.

THE MATCHER KNOWS ONLY THE CHILDREN THE ASKER MAY SEE (`visible_children`,
the one scope rule). Another social worker's child is not in the list, so their
name is not recognised, stays in the question, and the model is never told it
is a child. Using a wider list would turn the masker into a way to ask "is this
name a child in the agency?".

What is masked, and what is deliberately not:

- a child's full name (as recorded, with the middle name, and without it), and
  "Reyes, Ana"; a last name on its own once it is a distinct word of four
  letters or more. NOT a first name on its own: "Maria", "Joy" and "Mark" are
  also words, and the model needs the question to read as a question. A first
  name typed alone therefore still reaches the model; the full name never
  does.
- Philippine mobile numbers in the shapes people type them, and email
  addresses.

Names are compared the way the duplicate check compares them (`_key`: trimmed,
case-folded, NFC), with accents removed on top, so "pena reyes" finds "Peña
Reyes" and "PEÑA" finds "Peña".
"""
import re
import unicodedata
from difflib import get_close_matches

from accounts.scoping import visible_children
from children.duplicates import _key

CHILD, PHONE, EMAIL = "CHILD", "PHONE", "EMAIL"

# An underscore parts words: "ana_reyes" is still the name.
_WORD = re.compile(r"[^\W_]+")

# Mobile numbers as people type them: 09171234567, 0917 123 4567,
# +63 917 123 4567, 639171234567, (0917) 123-4567, 917-123-4567.
_PHONE = re.compile(
    r"(?<!\d)\(?(?:(?:\+?63|0)[\s.\-]?)?9\d{2}\)?[\s.\-]?\d{3}[\s.\-]?\d{4}(?!\d)")
_EMAIL = re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+")

# A last name that is one short or ordinary word would take the question's own
# words with it: "Ang" is a surname and also Tagalog for "the", and a masked
# "Sino ang mga bata..." routes to nothing. Under four letters a surname is
# masked only as part of a full name. These are the longer words a question is
# made of.
_MIN_ALONE = 4
_QUESTION_WORDS = frozenset({
    "sino", "bata", "batang", "mga", "ilan", "ilang", "kids", "child", "children",
    "case", "cases", "staff", "user", "users", "today", "tomorrow", "yesterday",
    "week", "month", "year", "this", "that", "with", "what", "which", "when",
    "have", "does", "from", "many", "show", "list", "find", "about", "tell",
    "mayroon", "walang", "kahapon", "bukas", "ngayon", "linggo", "buwan", "taon",
})

# Words that can stand just before a last name without being part of a name:
# particles, honorifics, function words, the verbs people type and the plain
# words for a child. A word not listed here is taken to belong to the name
# typed; a wrong guess only costs a "Did you mean". "may" and "will" are left
# out: both are first names. So is a capitalised "Kay" (see `_typed_name`).
# Single letters are handled there too, as middle initials.
_NOT_A_NAME = frozenset("""
si ni kay kina sina ang yung iyong mr ms mrs sir maam ma dr atty po ho opo
a an the of for on in at to by from with about and or but if is are was were be
compare
has have had do does did can could would should i me my we our us you your he
him his she her they them their it its this that these those re ll ve abt
what who whom how why when where which give get see view look up check find
show open tell summarize summarise summary record records case cases file
history progress report info details status update updates regarding please
pls child children kid kids new also just only not no any all
baby girl boy patient client minor student named called surname need want
see seeing session sessions visit appointment last next had got
hello hi hey ok okay thanks thank kumusta kamusta musta salamat
mga na ng sa ay at o ba din rin daw raw pa naman lang nga kasi kung kapag
ano sino saan kailan bakit paano meron wala tungkol kaso batang pakita ipakita
buksan tingnan patingin ako ko mo ka ikaw siya niya nila namin natin kami tayo
ito iyan iyon yan yun dito doon
discuss describe explain brief share pull bring display send recap review analyze
background profile kwento balita wat wats abt catch up need quick overview rundown
book cancel move reschedule edit add print export upload download call text email
message visit meet contact assess monitor track know want like help remind latest
current full whole entire complete recent everything anything something hows whats
gusto ikwento sabihin basahin hanapin kunin ilabas nasaan kelan anong para pwede
puwede paki okay ayos
am ate kuya babae little young dear teenager both between hanap pakihanap
pakikuha pacheck search searching lookup retrieve fetch read load gimme plz
kmusta kumsta asan assessment interview results information data detail study
name worker detalye kalagayan impormasyon
""".split())
# What a name follows: here a lower-case "kay", "baby", "boy" or "girl" is the
# name typed, not the particle or a description.
_BEFORE_FIRST_NAME = frozenset({"about", "of", "for", "on", "with"})
_BEFORE_BABY = frozenset({"about", "of", "on", "ni", "si", "kay"})
# Before a whole recorded name, a lower-case word is taken for a first name only
# at the start of the text or right after one of these: elsewhere it is a verb,
# a typo or a description far more often than a name. These four never are.
_INTRODUCES = frozenset({"about", "of", "on", "si", "ni", "kay"})
_NOT_BEFORE_A_FULL_NAME = frozenset({"kay", "baby", "boy", "girl"})
# A question may also open by asking after somebody: then a lower-case word
# before the whole name is taken for a first name too.
_GREETINGS = frozenset("hi hello hey ok okay so and po good morning afternoon "
                       "evening uy day pm am magandang umaga hapon gabi".split())
_ASKS_AFTER = (("kumusta",), ("kamusta",), ("musta",), ("kmusta",), ("hows",),
               ("how", "is"), ("how", "s"), ("how", "was"), ("how", "are"),
               ("who", "is"), ("who", "s"))
_ASKING_FILLERS = frozenset({"na", "po", "naman"})
# Words that describe the child asked after. Read there and nowhere else: many
# are also names, and "Tito Reyes" or "Nene Ulep" must stay somebody else.
_FOND = frozenset("""
yata kaya pala talaga lagay pasyente kliyente alaga anak kapatid poor sweet our
eh uli ulit nene neneng totoy inday bunso bunsong lil cute brave ward orphan
lola tita tito handle handles assigned master miss beautiful foster panganay
everyone aking ating itong tong bagong makulit pong nmn bebe resident
transferee adoptee newcomer sick shy happy lovely precious dearest therapy
sitwasyon toddler sila school grades pasok court hearing health kalusugan
pakiramdam mood behavior behaviour buhay placement adoption application papers
dokumento attendance adjustment recovery counselling things lahat really
guardian nanay tatay mama papa mother father parent lawyer teacher
""".split())
# Endings that are part of a name, and ordinary words that often follow one
# ("how is ulep doing"), on top of the lists above.
_NAME_ENDINGS = frozenset({"jr", "sr", "ii", "iii", "iv"})
_AFTER_NAME = frozenset("""
doing done feeling been lately now currently yet still so far again too there
here schedule scheduled appointment appointments consent consents flag flags
flagged report reports survey surveys referral medical psychologist follow
followup up seen booked booking latest recent profile age birthday address
custodian plan treatment notes remarks problem problems concern concerns needs
free available ready said says sana visit attend attended come coming came
missing due overdue ngayong ulit muna may monday tuesday wednesday thursday
friday saturday sunday lunes martes miyerkules huwebes biyernes sabado
before after later mamaya maya bago noong nung say soon
""".split())
# Of those, the ones that are also names: written as one ("Reyes, Maya",
# "Ulep Say") they stay part of the name.
_ALSO_NAMES = frozenset({"maya", "bago", "say", "soon"})
# What may sit between two words of one name.
_NAME_GAP = " \t\r\n-_.'\u2019"
_APOSTROPHES = ("'", "\u2019")


def fold(text):
    """`text` as the duplicate check sees it, accents removed as well.

    Returns (folded, origin): for every character of `folded`, the index in
    `text` it came from, so a match can be cut out of the original. Each
    character is folded on its own, which keeps that map exact; whitespace is
    kept as a space, since `_key` would collapse it away and run words
    together.
    """
    out, origin = [], []
    for i, ch in enumerate(text):
        if ch.isspace():
            out.append(" ")
            origin.append(i)
            continue
        for c in unicodedata.normalize("NFKD", _key(ch)):
            if not unicodedata.combining(c):
                out.append(c)
                origin.append(i)
    return "".join(out), origin


def _words(text):
    return tuple(_WORD.findall(fold(str(text or ""))[0]))


def _usable_alone(words):
    """Whether a name of these words may be masked when it stands by itself."""
    if len(words) != 1:
        return bool(words)
    return len(words[0]) >= _MIN_ALONE and words[0] not in _QUESTION_WORDS


class Masker:
    """Masks one request's text, remembers what each token stands for, and
    puts it back into the arguments the model returns.

    One instance per request: it reads the requester's own children once, and
    the tokens it hands out are the ones the model is shown and the audit row
    keeps, so a name means the same token in the question and in the stored
    tool call.
    """

    def __init__(self, request):
        self._phrases = {}           # words -> pks of the children it names
        self._between = {}           # first words -> {last words -> pks}
        self._fullname = {}          # pk -> the recorded full name
        self._lasts = set()          # phrases that are a last name only
        self._fuller = set()         # phrases that say more than that
        self._own = {}               # pk -> every word of that child's name
        self._middle = {}            # pk -> the recorded middle name's words
        self._longest = 1
        self._load(request)
        self._first_lens = sorted({len(first) for first in self._between})
        self._tokens = {}            # (kind, identity) -> token
        self.mapping = {}            # token -> what goes back in its place
        self._before = {}            # identity -> words typed before the token
        self._prefixes = {}          # token -> the same
        self._behind = {}            # identity -> words typed after the token
        self._suffixes = {}          # token -> the same

    def _load(self, request):
        rows = visible_children(request).values_list(
            "pk", "fullname", "first_name", "middle_name", "last_name")
        for pk, fullname, first, middle, last in rows:
            self._fullname[pk] = fullname
            full = _words(fullname)
            first, middle, last = _words(first), _words(middle), _words(last)
            if not (first or last) and len(full) >= 2:
                # A record that holds only the composed name (older records,
                # and every test fixture).
                first, last = full[:1], full[-1:]
            self._own[pk] = set(full + first + middle + last)
            self._middle[pk] = middle
            self._lasts.add(last)
            self._fuller.update((first + middle + last, first + last, last + first))
            if full != last:
                self._fuller.add(full)
            # Recorded as written, with and without the middle name, the way
            # a list prints it ("Reyes, Ana"), and the last name alone.
            for phrase in (full, first + middle + last, first + last,
                           last + first, last):
                if _usable_alone(phrase):
                    self._phrases.setdefault(phrase, set()).add(pk)
                    self._longest = max(self._longest, len(phrase))
            if first and last:
                # "Ana M. Reyes" and "Ana Marie Reyes" for a record that holds
                # no middle name, or a different one: one word of any kind
                # between the first name and the last.
                self._between.setdefault(first, {}).setdefault(last, set()).add(pk)
                self._longest = max(self._longest, len(first) + 1 + len(last))

    def fork(self):
        """A masker that knows the same children but has handed out no tokens
        yet, without reading them again: for masking a list of separate texts,
        each of which starts again at CHILD."""
        other = object.__new__(Masker)
        other.__dict__.update(self.__dict__)
        other._tokens = {}
        other.mapping = {}
        other._before = {}
        other._prefixes = {}
        other._behind = {}
        other._suffixes = {}
        return other

    # --- finding ----------------------------------------------------------

    def _spans(self, text):
        """[(start, end, kind, identity, restore_with)] over `text`, none
        overlapping: mail and numbers first, then names, longest first."""
        found, taken = [], []
        for kind, pattern in ((EMAIL, _EMAIL), (PHONE, _PHONE)):
            for m in pattern.finditer(text):
                if any(m.start() < e and s < m.end() for s, e in taken):
                    continue
                taken.append((m.start(), m.end()))
                typed = m.group()
                identity = typed.lower() if kind == EMAIL else re.sub(r"\D", "", typed)[-10:]
                found.append((m.start(), m.end(), kind, identity, typed))

        if self._phrases:
            folded, origin = fold(text)
            tokens = []
            for m in _WORD.finditer(folded):
                start = origin[m.start()]
                end = origin[m.end() - 1] + 1
                while end < len(text) and unicodedata.combining(text[end]):
                    end += 1       # a decomposed accent belongs to its letter
                tokens.append((m.group(), start, end))
            words = [t[0] for t in tokens]
            # The last name found standing alone just before: (the token after
            # it, j, k) as `_typed_name` returns them.
            alone = None
            i = 0
            while i < len(tokens):
                n, pks = self._longest_at(words, i)
                if n and not any(tokens[i][1] < e and s < tokens[i + n - 1][2]
                                 for s, e in taken):
                    start, end = tokens[i][1], tokens[i + n - 1][2]
                    typed = text[start:end]
                    phrase = tuple(words[i:i + n])
                    j = k = i
                    lone = phrase in self._lasts and phrase not in self._fuller
                    if lone:
                        if (alone and alone[0] == i and not
                                text[tokens[i - 1][2]:start].strip(_NAME_GAP)):
                            # Two last names in a row are one typed name, not
                            # two children.
                            _, j, k = alone
                            found.pop()
                            taken.pop()
                            own = set().union(*(self._own[pk] for pk in pks))
                            if all(w in own or len(w) == 1 for w in words[k:i]):
                                start, k = tokens[j][1], j
                                typed, j = text[start:end], i
                        else:
                            j, k = self._typed_name(text, tokens, i, pks, taken)
                        alone = (i + n, j, k)
                    else:
                        # One more word before a fuller name ("kim genoveva
                        # ulep"), unless it is one that often precedes a name
                        # ("schedule genoveva ulep").
                        j, k = self._typed_name(text, tokens, i, pks, taken)
                        if k < j and not self._first_name_at(text, tokens, k):
                            k = j
                    # Words after the name: `after` ends the ones that join the
                    # span, `tail` the ones that stay in the text but go back
                    # with the name ("ana reyes cruz").
                    after, tail = self._words_after(
                        text, tokens, i + n, pks, lone=lone, first=k == i)
                    if k < i or tail > i + n:
                        # "Kim Ulep" or "Ana Reyes Cruz" where only an Ulep or
                        # an Ana Reyes is on record: somebody else may be
                        # meant, so what was typed goes back and the lookup
                        # says it is not an exact match.
                        start, end = tokens[j][1], tokens[after - 1][2]
                        identity = ("typed", tuple(words[k:tail]))
                        restore = text[tokens[k][1]:tokens[tail - 1][2]]
                        if words[k] == "kay":
                            # Taken as the first name, so the lookup must
                            # read it as one.
                            restore = "K" + restore[1:]
                        if k < j:
                            self._before[identity] = text[tokens[k][1]:start].strip()
                        if tail > after:
                            self._behind[identity] = text[end:tokens[tail - 1][2]].strip(" ,-_")
                    elif not self._middle_agrees(phrase, pks):
                        identity, restore = ("typed", phrase), typed
                    elif len(pks) == 1:
                        # One child: the same child whichever way it was
                        # written, and the recorded name goes back.
                        (pk,) = pks
                        identity, restore = pk, self._fullname[pk] or typed
                    else:
                        identity, restore = tuple(words[i:i + n]), typed
                    found.append((start, end, CHILD, identity, restore))
                    taken.append((start, end))
                    i = after
                else:
                    i += 1

        return sorted(found)

    def _typed_name(self, text, tokens, i, pks, taken):
        """For a last name found alone at tokens[i]: (j, k), where tokens[j:i]
        are capitalised words that belong to the name as typed, and tokens[k:j]
        reaches back to one more that probably does (typed in lower case, or
        the first word of the text) and so stays where it is. (i, i) where
        every word before it is the child's own, or not part of a name."""
        own = set().union(*(self._own[pk] for pk in pks))
        # In a question typed all in capitals, capitals say nothing.
        caps = not any(c.islower() for c in text)

        def initial(n):
            """A single letter written as one. Without its full stop only a
            capital consonant counts ("I", "a" and "o" are words)."""
            word, start, end = tokens[n]
            return len(word) == 1 and (text[end:end + 1] == "." or (
                not caps and text[start].isupper() and word not in "aiou"))

        def part(n):
            word, start, end = tokens[n]
            if (text[end:tokens[n + 1][1]].strip(_NAME_GAP) or not word.isalpha()
                    or any(start < e and s < end for s, e in taken)):
                return False
            if word in own:
                return True
            if word == "c" and text[end:end + 1] != ".":
                return False    # "c Ulep": the texting spelling of "si"
            if len(word) == 1:
                # An initial, unless it is the tail of "What's".
                if text[start - 1:start] in _APOSTROPHES:
                    return False
                return n > 0 or initial(n)
            capital = not caps and text[start].isupper()
            before = tokens[n - 1][0] if n else ""
            if word == "kay" and (capital or before in _BEFORE_FIRST_NAME):
                return True     # the first name Kay, not the particle
            if before == "baby" and n > 1:
                before = tokens[n - 2][0]   # "about baby boy Ulep"
            if word in ("baby", "boy", "girl") and (capital or before in _BEFORE_BABY):
                return True
            return word not in _NOT_A_NAME and word not in _QUESTION_WORDS

        def foreign(n):
            word, start, end = tokens[n]
            if len(word) > 1:
                return word not in own
            # "K. Ulep": an initial no word of the child's name begins with.
            return (initial(n) and part(n)
                    and not any(o.startswith(word) for o in own))

        j = i
        while (not caps and j > 1 and part(j - 1)
               and text[tokens[j - 1][1]].isupper()):
            j -= 1
        m = j - 1
        while m >= 0 and part(m) and not foreign(m):
            m -= 1
        k = j
        # The first word of the text counts only when no other first name was
        # taken in before it ("Discuss Kim Ulep" opens with a verb), and a
        # word after "the" is describing the child.
        if (m >= 0 and part(m)
                and not (m == 0 and any(foreign(n) for n in range(j, i)))
                and not (m and tokens[m - 1][0] in ("the", "a", "an")
                         and not text[tokens[m][1]].isupper())):
            k = m
        if not any(foreign(n) for n in range(k, i)):
            return i, i
        return j, k

    @staticmethod
    def _first_name_at(text, tokens, k):
        """Whether the word at `k`, typed before a whole recorded name, may be
        a first name that makes it somebody else's."""
        word, start, _ = tokens[k]
        # "Will Genoveva Ulep attend?" asks; "will" is a first name elsewhere.
        if word in _AFTER_NAME or word == "will":
            return False
        if word in _NOT_BEFORE_A_FULL_NAME and not text[start].isupper():
            return False
        if k:
            if tokens[k - 1][0] in _INTRODUCES or text[start].isupper():
                return True
            before = [t[0] for t in tokens[:k]]
            while before and before[-1] in _ASKING_FILLERS:
                before.pop()
            before = tuple(before)
            # "Who is handling ..." and "who is assigned ..." name no one.
            if (before[-2:] in (("who", "is"), ("who", "s"))
                    and len(word) >= 6 and word.endswith(("ing", "ed"))):
                return False
            return (any(before[-len(said):] == said
                        and _GREETINGS.issuperset(before[:-len(said)])
                        for said in _ASKS_AFTER)
                    and len(word) >= 3 and word not in _FOND
                    and not get_close_matches(word, _NOT_A_NAME, 1, 0.85))
        # The opening word: a mistyped "summary" is no name.
        return len(word) < 5 or not get_close_matches(word, _NOT_A_NAME, 1, 0.85)

    def _words_after(self, text, tokens, n, pks, *, lone, first):
        """(after, tail) for the words that follow a name ending at tokens[n].

        More of a name: "Ana Reyes Cruz", "Genoveva Ulep Jr.", and after a
        last name alone "Ulep Kim" or "Ulep, Kim" (`first`: nothing typed
        before it was taken). Capitalised ones join the span; in lower case
        they stay in the text and only go back with the name.
        """
        own = set().union(*(self._own[pk] for pk in pks))
        words = [t[0] for t in tokens]
        caps = not any(c.islower() for c in text)
        after = end = n
        while end < len(tokens):
            word, start, _ = tokens[end]
            gap = text[tokens[end - 1][2]:start].strip(" \t\r\n-_")
            comma = gap == "," and end == n and lone and first
            if ((gap and not comma) or not word.isalpha() or len(word) < 2
                    or word in own):
                break
            if word not in _NAME_ENDINGS:
                if (word in _NOT_A_NAME or word in _QUESTION_WORDS
                        or (word in _AFTER_NAME and not (
                            word in _ALSO_NAMES and (
                                comma or (not caps and text[start].isupper())
                                or (lone and word == "maya"))))):
                    break
                size, _ = self._longest_at(words, end)
                # Another child's last name right after a whole name is that
                # name going on; any other recorded name is its own.
                if size and (lone or tuple(words[end:end + size]) not in self._lasts):
                    break
            end += 1
            if word in _NAME_ENDINGS or (not caps and text[start].isupper()) or (
                    end - 1 > n and after == end - 1):
                after = end
        return after, end

    def _middle_agrees(self, phrase, pks):
        """False where the middle word typed is not any of these children's
        recorded middle name or its initial: that is somebody else."""
        if phrase in self._phrases:
            return True

        def agrees(pk):
            recorded = self._middle[pk]
            firsts = self._own[pk]
            if not recorded:
                # An initial says nothing; a whole word is another name.
                return all(len(w) == 1 for w in phrase[1:-1] if w not in firsts)
            return any(
                w == r or (len(r) == 1 and w.startswith(r))
                or (len(w) == 1 and r.startswith(w))
                for w in phrase[1:-1] if w not in firsts - set(recorded)
                for r in recorded)

        return any(agrees(pk) for pk in pks)

    def _longest_at(self, words, i):
        """(length, pks) of the longest name that starts at words[i], or
        (0, None)."""
        best, pks = 0, None
        for n in range(min(self._longest, len(words) - i), 0, -1):
            found = self._phrases.get(tuple(words[i:i + n]))
            if found:
                best, pks = n, found
                break
        for f in self._first_lens:
            for last, found in self._between.get(tuple(words[i:i + f]), {}).items():
                n = f + 1 + len(last)
                if n > best and tuple(words[i + f + 1:i + n]) == last:
                    best, pks = n, found
        return best, pks

    def _token(self, kind, identity, restore, *, whole):
        """The token for this thing: the same one each time it comes up."""
        token = self._tokens.get((kind, identity))
        if token is None:
            known = sum(1 for k, _ in self._tokens if k == kind)
            # A single one is just "CHILD"; several are told apart by number.
            token = kind if (whole == 1 and not known) else f"{kind} {known + 1}"
            self._tokens[(kind, identity)] = token
            self.mapping[token] = restore
            if identity in self._before:
                self._prefixes[token] = self._before[identity]
            if identity in self._behind:
                self._suffixes[token] = self._behind[identity]
        return token

    # --- masking ----------------------------------------------------------

    def mask_text(self, text):
        """`text` with every name, number and address replaced by its token."""
        text = str(text or "")
        spans = self._spans(text)
        if not spans:
            return text
        distinct = {}
        for _s, _e, kind, identity, _r in spans:
            distinct.setdefault(kind, set()).add(identity)
        out, at = [], 0
        for start, end, kind, identity, restore in spans:
            out.append(text[at:start])
            out.append(self._token(kind, identity, restore,
                                   whole=len(distinct[kind])))
            at = end
        out.append(text[at:])
        return "".join(out)

    # --- putting back -----------------------------------------------------

    def restore(self, value):
        """`value` with each token swapped for what it stood for.

        Strings, and the strings inside dicts and lists; anything else comes
        back as it was. A string that IS a token, in any case, is replaced
        whole - the model sometimes writes "Child" - but a token inside longer
        text only when written exactly, because "child" is also an ordinary
        word in an argument like "child neglect".
        """
        if isinstance(value, dict):
            return {k: self.restore(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.restore(v) for v in value]
        if not isinstance(value, str) or not self.mapping:
            return value
        whole = value.strip().casefold()
        for token, original in self.mapping.items():
            if whole == token.casefold():
                return original
        for token in sorted(self.mapping, key=len, reverse=True):
            # "kim CHILD" goes back as "kim ulep", not "kim kim ulep", and
            # "CHILD cruz" likewise.
            before = self._prefixes.get(token, "").rstrip(".")
            lead = rf"(?:(?i:{re.escape(before)})[\s.'\-_]+)?" if before else ""
            behind = self._suffixes.get(token)
            trail = rf"(?:[\s,\-_]+(?i:{re.escape(behind)})(?!\w))?" if behind else ""
            value = re.sub(rf"(?<!\w){lead}{re.escape(token)}(?!\w){trail}",
                           lambda _m, o=self.mapping[token]: o, value)
        return value


def mask(question, request):
    """(masked question, mapping) for `question` as `request`'s user may see it.

    `mapping` is token -> what to put back: the child's recorded name where
    what was typed names exactly one of the requester's children, else the
    text as it was typed. Nothing the requester cannot see is recognised.
    """
    masker = Masker(request)
    masked = masker.mask_text(question)
    return masked, dict(masker.mapping)
