"""Direct identifiers in a data file that would be shared: read column by column.

A file the author declared synthetic or listed in `package.share` is deposited whole, and
the declaration is all that says it holds nobody. Each column is read for:

- **its name**, where it names a person, their date of birth, how to reach them or a number
  that is theirs alone (`NAMED`): `name`, `last_name`, `prenom`, `date_of_birth`, `dob`,
  `email`, `phone`, `address`, `mrn`, `nhs_number`, `ssn`. A name is compared once written
  plainly (`plain`): `DateOfBirth`, `Date of birth` and `date-of-birth` are one.
- **its values**: e-mail addresses anywhere in a cell, and national and card numbers with
  their checks (`numbers`). A weak kind is counted only where it is most of the column's
  values (`WEAK_SHARE`).

A finding names the file, the column and how many values match, never a value. Where a
header itself has the shape of a value, so that the file has no header and its first row
is data, the column is named by its place. Only delimited text is read (CSV, TSV and the
like, `TABLES`); a data file of another format, a spreadsheet, an R or SAS file or an
archive, is said as not read (`UNREAD`), since nothing looked in it.
"""

from __future__ import annotations

import codecs
import csv
import io
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

from manuscript_guard.findings import cut
from manuscript_guard.said import in_turn, say

from . import numbers

#: The suffixes read as delimited text.
TABLES = frozenset({".csv", ".tsv", ".tab", ".psv", ".txt", ".dat"})
#: The suffixes of data files that are not read, so that each is said.
UNREAD = frozenset({
    ".xlsx", ".xlsm", ".xls", ".ods", ".rds", ".rda", ".rdata", ".sav", ".zsav", ".por",
    ".dta", ".sas7bdat", ".xpt", ".parquet", ".feather", ".arrow", ".h5", ".hdf5", ".mat",
    ".sqlite", ".db", ".duckdb", ".json", ".jsonl", ".ndjson", ".xml", ".zip", ".gz", ".bz2",
    ".xz", ".7z", ".pkl", ".pickle", ".fst", ".qs", ".dbf", ".mdb", ".accdb",
})  # fmt: skip
#: The share of a column's values a weak kind must be before it is said.
WEAK_SHARE = 0.5

#: Not `nombre` alone, a name in Spanish and a count in French, under which French tables
#: write how many (round 1 of #937); Spanish names its column of names more fully as well.
_PERSON = """name full_name fullname first_name firstname last_name lastname surname
family_name given_name given_names middle_name maiden_name birth_name forename forenames
initials nom prenom prenoms nom_prenom nom_de_famille nom_naissance nom_de_naissance
nom_usage nom_marital vorname nachname familienname geburtsname nombre_completo
nombre_y_apellidos nombres_y_apellidos nombre_apellidos apellido apellidos primer_apellido
segundo_apellido cognome sobrenome naam voornaam achternaam shimei namae"""
_BIRTH = """dob date_of_birth birth_date birthdate birthday birth_day date_birth dateofbirth
birth_dt dt_birth date_naissance date_de_naissance ddn dt_naissance naissance
geburtsdatum geburtstag fecha_nacimiento fecha_de_nacimiento data_nascimento
data_de_nascimento data_di_nascita data_nascita geboortedatum seinengappi"""
_CONTACT = """email e_mail email_address mail mail_address courriel phone phone_number
telephone telephone_number tel mobile mobile_phone cell_phone cellphone portable fax
address street street_address home_address postal_address adresse adresse_postale rue
anschrift strasse direccion indirizzo endereco telefono telefon"""
_NUMBER = """ssn social_security_number social_security nir nss numero_securite_sociale
num_secu nhs_number nhs_no nhs chi_number mrn medical_record_number medical_record
hospital_number patient_number ipp nip passport passport_number passport_no national_id
national_number national_identity_number insurance_number health_insurance_number bsn
personnummer my_number aadhaar cpf pesel driver_license driving_licence licence_number"""
#: The people a column of a record names, before its kind: `patient_name`, `mother_dob`.
#: Not `pt`: in pharmacovigilance `pt_name` is MedDRA's preferred term, and was said in five
#: projects of real data where it was tried.
_WHOSE = ("patient", "subject", "participant", "respondent", "person", "case",
          "mother", "father", "parent", "child", "spouse", "partner", "contact", "next_of_kin",
          "carer", "caregiver", "doctor", "physician", "gp", "nurse", "reporter", "user")
NAMED = {say("a person's name"): frozenset(_PERSON.split()),
         say("a date of birth"): frozenset(_BIRTH.split()),
         say("how to reach a person"): frozenset(_CONTACT.split()),
         say("a number that is a person's alone"): frozenset(_NUMBER.split())}  # fmt: skip


#: Each kind of value a column may hold (`numbers`), as the sentence says it: a translation
#: changes some of these words, "card number", and keeps others, "NHS number".
KINDS = {str(kind): kind for kind in (
    say("e-mail address"), say("card number"), say("IP address"), say("French NIR"),
    say("Belgian national number"), say("Swiss AHV number"), say("Norwegian birth number"),
    say("Brazilian CPF"), say("NHS number"), say("Dutch BSN"), say("Canadian SIN"),
    say("US Social Security number"), say("Japanese My Number"), say("Aadhaar number"),
    say("Polish PESEL"), say("Turkish identity number"), say("Spanish DNI or NIE"),
    say("Swedish personal number"), say("Finnish personal identity code"),
    say("Chinese resident identity number"),
)}  # fmt: skip


def plain(name: str) -> str:
    """A column's name written plainly: ASCII, small letters, words joined by `_`."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    split = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", ascii_name)
    return re.sub(r"[^a-z0-9]+", "_", split.lower()).strip("_")


def named_for(name: str) -> str | None:
    """What a column's name says it holds, of `NAMED`, or None."""
    written = plain(name)
    whose = next((w for w in _WHOSE if written.startswith(w + "_")), None)
    candidates = (written, written[len(whose) + 1 :] if whose else None)
    for kind, names in NAMED.items():
        if any(c in names for c in candidates if c):
            return kind
    return None


@dataclass
class Column:
    """What one column holds: its name as the file gives it, its place, how many of its
    values are not empty, and how many of them are of each kind."""

    name: str
    place: int
    filled: int = 0
    strong: Counter = field(default_factory=Counter)
    weak: Counter = field(default_factory=Counter)

    def label(self) -> str:
        """How the finding names the column: by its name, or by its place where the name
        itself has the shape of a value."""
        value_like = numbers.email(self.name) or numbers.strong_in(self.name) or \
            numbers.weak_of(self.name.strip())  # fmt: skip
        cleaned = cut("".join(c for c in self.name if c.isprintable()).strip(), 60)
        if value_like or not cleaned:
            return say("column {place}", place=self.place)
        return say("column {name}", name=repr(cleaned))

    def kinds(self) -> list[tuple[str, int]]:
        """Each kind of value the column holds, with how many values: a weak kind only where
        it is most of the column."""
        found = dict(self.strong)
        for kind, count in self.weak.items():
            if self.filled and count >= WEAK_SHARE * self.filled:
                found[kind] = max(found.get(kind, 0), count)
        return sorted(found.items())


def _delimiter(first: str, suffix: str) -> str:
    if suffix in (".tsv", ".tab"):
        return "\t"
    if suffix == ".psv":
        return "|"
    counted = {d: first.count(d) for d in (",", ";", "\t", "|")}
    best = max(counted, key=counted.get)
    return best if counted[best] else ","


_DIGITS = re.compile(r"\d")


def _read_cell(column: Column, cell: str) -> None:
    cell = cell.strip()
    if not cell:
        return
    column.filled += 1
    if "@" in cell and (count := numbers.email(cell)):
        column.strong["e-mail address"] += count
    if len(_DIGITS.findall(cell)) >= 7:
        for kind in numbers.strong_in(cell):
            column.strong[kind] += 1
    if len(cell) <= 39 and (kind := numbers.weak_of(cell)) is not None:
        column.weak[kind] += 1


def read_table(read, suffix: str) -> list[Column]:
    """Each column of a delimited file read from the binary handle `read` gives, with what
    it holds; every row is read."""
    with read() as raw:
        head = raw.read(4)
        raw.seek(0)
        encoding = "utf-16" if head[:2] in (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE) else \
            "utf-8-sig"  # fmt: skip
        text = io.TextIOWrapper(raw, encoding=encoding, errors="replace", newline="")
        first = text.readline()
        reader = csv.reader(io.StringIO(first), delimiter=_delimiter(first, suffix))
        header = next(reader, [])
        columns = [Column(name, place) for place, name in enumerate(header, 1)]
        rows = csv.reader(text, delimiter=_delimiter(first, suffix))
        try:
            for row in rows:
                for at, cell in enumerate(row):
                    if at >= len(columns):
                        columns.append(Column("", at + 1))
                    _read_cell(columns[at], cell)
        except csv.Error:
            pass  # a row csv cannot read ends what is read; what was read is said
    return columns


@dataclass(frozen=True)
class Identified:
    """One column of a file that holds direct identifiers: how the finding names it, what
    its name says, and each kind of value with how many values."""

    column: str
    named: str | None
    kinds: tuple[tuple[str, int], ...]

    def said(self) -> str:
        parts = [say("its name says {what}", what=self.named)] if self.named else []
        parts += [say("{kind}, {count} value" if count == 1 else "{kind}, {count} values",
                      kind=KINDS.get(kind, kind), count=count)
                  for kind, count in self.kinds]  # fmt: skip
        return say("{column}: {found}", column=self.column, found=in_turn(parts))


def identifiers_in(read, suffix: str) -> list[Identified]:
    """Each column of a delimited file that holds direct identifiers."""
    found = []
    for column in read_table(read, suffix):
        named, kinds = named_for(column.name), column.kinds()
        if named or kinds:
            found.append(Identified(column.label(), named, tuple(kinds)))
    return found


__all__ = ["NAMED", "TABLES", "UNREAD", "WEAK_SHARE", "Identified", "identifiers_in",
           "named_for", "plain", "read_table"]
