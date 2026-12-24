# This package's version, as DESCRIPTION gives it, written into each fragment: the release
# in which the package last changed. Raised by `python tools/r_version.py raise`, at a
# release, and by nothing else.
mg_package_version <- "0.2.573"

#' Find the project root
#'
#' Walks upwards looking for paper.yaml, the way git looks for .git.
#'
#' @param start Directory to start from. Defaults to the working directory.
#' @return Absolute path to the project root.
#' @export
mg_find_root <- function(start = getwd()) {
  current <- normalizePath(start, winslash = "/", mustWork = TRUE)
  repeat {
    if (file.exists(file.path(current, "paper.yaml"))) {
      return(current)
    }
    parent <- dirname(current)
    if (identical(parent, current)) {
      stop("no paper.yaml found in ", start, " or any parent directory", call. = FALSE)
    }
    current <- parent
  }
}

#' Check that an explicit display is a rendering of its own value
#'
#' Mirrors `_check_display_matches` in the Python emitter, and must keep mirroring it: the
#' results fragment is a cross-language contract, and a rule enforced on one side only is a
#' rule an author can step around by switching language.
#'
#' Nothing used to compare the two, so one call could publish a fabricated estimate and a
#' fabricated interval at once. Only numbers are checked; a string value is its own display,
#' and a label such as "2015-2024" is a value rather than a rounding of one.
#' @noRd
mg_check_display <- function(key, value, display) {
  # A string that is an ISO date is printed as that date or a coarser statement of it,
  # as Python's `display_problem` holds it.
  if (is.character(value) && length(value) == 1) {
    problem <- mg_date_display_problem(value, display)
    if (!is.null(problem)) stop(key, ": ", problem, call. = FALSE)
    return(invisible(NULL))
  }
  if (is.logical(value) || !is.numeric(value)) {
    return(invisible(NULL))
  }
  # digits, optional decimals, optional exponent, optional unit carrying no digits of its
  # own. Without that last condition "(95% CI 2.10 to 7.02)" parses as the unit of 3.84.
  # The leading comparator is not decoration. "<0.001" is how a p-value too small to state
  # is written, and R rejected it while Python accepted it - so an analysis emitting a
  # rounded p-value was legal in one language and an error in the other, which is exactly
  # the divergence the docstring above warns about. Found by a cross-language test rather
  # than by reading: both emitters have to be exercised on the same input, or "mirrors" is
  # only a claim.
  # The exponent has two spellings, and the second is the one a paper is written in:
  # 3.2e-9 as a programmer types it, "3.2 x 10^-9" with superscripts as a journal prints it.
  # Without it a p-value worth stating precisely could be written only in a notation no
  # journal uses, and the alternative an author reaches for is `digits`, which rounds it away.
  # The number's third form has no leading zero, as APA prints a p or an r: ".661",
  # "< .001", as Python accepts it. Nothing holds it to values under one; it is held to its
  # value like the others.
  pattern <- paste0(
    "^\\s*(<=|>=|<|>|\u2264|\u2265)?\\s*([-+\u2212]?)",
    "((?:\\d{1,3}(?:[,\u00a0\u202f ]\\d{3})+(?:\\.\\d+)?)|(?:\\d+(?:\\.\\d+)?)|(?:\\.\\d+))",
    "(?:[eE]([-+]?\\d+)",
    "|\\s*[x\u00d7*]\\s*10\\s*(?:\\^|\\*\\*)?\\s*",
    "([-+\u2212]?[0-9]+|[\u207b\u207a]?[\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079]+))?",
    "\\s*(%|[^\\s\\d][^\\d]*?)?\\s*$"
  )
  parts <- regmatches(display, regexec(pattern, display, perl = TRUE))[[1]]
  if (length(parts) == 0) {
    stop(
      key, ": display '", display, "' is not a rendering of ", format(value),
      ". A display carries one number, optionally with a unit - an interval or a sentence ",
      "belongs in separate keys, so each part can be quoted and checked on its own",
      call. = FALSE
    )
  }

  text <- gsub("[,\u00a0\u202f ]", "", parts[4])
  if (identical(parts[3], "-") || identical(parts[3], "\u2212")) {
    text <- paste0("-", text)
  }
  exponent <- mg_exponent(parts[5], parts[6])
  if (nzchar(exponent)) {
    text <- paste0(text, "e", exponent)
  }

  shown <- as.numeric(text)

  if (!nzchar(parts[2]) && is.infinite(value)) {
    # A number's tolerance is infinite for an infinite value, so "7.02" was taken for an
    # unbounded limit (round 2 of #812). A comparator on its side is what it prints, and
    # "100+" above, whose "+" reads as a unit (round 3), as in Python.
    if (value > 0 && identical(parts[7], "+")) {
      return(invisible(NULL))
    }
    stop(
      key, ": display '", display, "' is a number, and the value is infinite: an unbounded ",
      "limit is printed as a comparator on its side, \">100\" or \"100+\" above, \"<-100\" ",
      "below",
      call. = FALSE
    )
  }
  if (nzchar(parts[2])) {
    # "<0.001" is true of any value below 0.001 and false of 0.4. Checking the direction
    # rather than the distance is the whole content of a comparator display.
    below <- parts[2] %in% c("<", "<=", "\u2264")
    satisfied <- if (below) value <= shown else value >= shown
    if (!satisfied) {
      stop(
        key, ": display '", display, "' says the value is ",
        if (below) "below " else "above ", format(shown), ", but it is ", format(value),
        call. = FALSE
      )
    }
    return(invisible(NULL))
  }

  decimals <- if (grepl("\\.", text)) nchar(sub("^[^.]*\\.", "", sub("e.*$", "", text))) else 0
  # Half a unit in the last place *shown*, and "shown" has to account for the exponent. The
  # Python side learned this and R did not: from the mantissa alone the tolerance is a fixed
  # ~0.005 however small the number is, so below about 1e-3 the check stopped meaning
  # anything - R accepted a display of "9.99e-6" for a value of 1.2e-6 while Python refused
  # it. The parity test never noticed, because none of its cases carried an exponent.
  power <- if (nzchar(exponent)) as.integer(exponent) else 0L
  tolerance <- 0.5 * (10^(power - decimals)) + abs(value) * 1e-9
  if (abs(shown - value) > tolerance) {
    stop(
      key, ": display '", display, "' reads as ", format(shown), ", but the value is ",
      format(value), ". Round it with `digits` rather than writing the number twice; if the ",
      "display is in different units, emit the value in those units and name them with `unit`",
      call. = FALSE
    )
  }
  invisible(NULL)
}

#' Displays that spell a missing value rather than say what the paper prints in its place,
#' compared without case and untrimmed, as Python compares them. Not "NA": not applicable
#' is something papers print (round 2 of #812).
#' @noRd
mg_missing_spellings <- c("nan", "inf", "-inf", "null", "none")

#' What makes a value no number to print, as a refusal says it
#'
#' NULL for a value that is one. Python's `missing_problem` is the same rule:
#' - "is NaN", or "is NA" for a numeric NA, whatever the display, since none renders it;
#' - "is infinite" with no display; with one, the display's own check decides, and an
#'   unbounded limit printed as a comparator (">100") was taken before, and is;
#' - "is NA" for a logical or a character NA with no display; with a display that spells a
#'   missing value ("nan", "NULL", "None"), that display is refused too, and with another it is
#'   the author saying what is printed in its place ("not estimable"), taken before, as
#'   Python takes None with one.
#'
#' Found writing a real paper (2026-11-26): with `digits`, a NaN stopped R with its own
#' "missing value where TRUE/FALSE needed", in the session's language and naming no key, and
#' a logical NA printed "FALSE".
#' @noRd
mg_missing_problem <- function(value, display = NULL) {
  if (length(value) != 1) {
    return(NULL)
  }
  if (is.numeric(value)) {
    if (is.nan(value)) return("is NaN")
    if (is.na(value)) return("is NA")
    if (is.infinite(value) && is.null(display)) return("is infinite")
    return(NULL)
  }
  if (!(is.logical(value) || is.character(value)) || !is.na(value)) {
    return(NULL)
  }
  if (is.null(display)) {
    return("is NA")
  }
  if (tolower(as.character(display)) %in% mg_missing_spellings) {
    return(paste0("is NA, and its display '", display, "' spells a missing value"))
  }
  NULL
}

#' Refuse a value that is no number to print, naming its key, in Python's words, ending in
#' what to do for that problem
#' @noRd
mg_missing_refusal <- function(key, problem, point = NULL) {
  then <- if (identical(problem, "is infinite") && !is.null(point)) {
    # interval() and control() take no display: an open end is emitted with value(), and a
    # control cannot have one (round 3 of #812), as Python says.
    end <- if (endsWith(key, "_low")) "low" else "high"
    shown <- if (identical(end, "low")) "<-100" else ">100"
    bound <- if (identical(key, point)) paste0(sub("\\.point$", "", point), ".ci_high") else key
    paste0("so there is no number to print. interval() and control() take no display: emit ",
           "the estimate as em$value(\"", point, "\", ...) and each end as em$value(\"", bound,
           "\", ..., display = \"", shown, "\", bounds = \"", point, "\", bound = \"", end,
           "\"), an open end with a comparator on its side. A control cannot have an open end")
  } else if (identical(problem, "is infinite")) {
    paste0("so there is no number to print. Say with `display` what the paper prints in its ",
           "place, a comparator such as \">100\" for an unbounded limit, or emit the key ",
           "only where there is a value")
  } else if (endsWith(problem, "spells a missing value")) {
    paste0("which is no number to print. Say with `display` what the paper prints in its ",
           "place (\"not estimable\"), or emit the key only where there is a value")
  } else {
    paste0("so there is no number to print. Find out why the analysis computed none (a ",
           "model that did not converge, a share whose denominator is 0) and emit the key ",
           "only where there is a value")
  }
  stop(key, ": the value ", problem, ", ", then, call. = FALSE)
}

#' Display string for a value
#'
#' Mirrors the Python emitter exactly, with one concession to R: a double holding a whole
#' number is treated as a count, because R has no integer literal that survives ordinary
#' arithmetic. A quantity that really is 3.0 and should read "3.00" therefore needs an
#' explicit `digits`. A value that is no number to print is refused first, before any
#' arithmetic reads it (`mg_missing_problem`).
#' @noRd
mg_display <- function(key, value, display, digits) {
  problem <- mg_missing_problem(value, display)
  if (!is.null(problem)) {
    mg_missing_refusal(key, problem)
  }
  if (!is.null(display)) {
    display <- as.character(display)
    mg_check_display(key, value, display)
    return(display)
  }
  if (is.logical(value)) {
    return(if (isTRUE(value)) "TRUE" else "FALSE")
  }
  if (is.character(value)) {
    return(value)
  }
  if (is.numeric(value)) {
    if (!is.null(digits)) {
      shown <- sprintf(paste0("%.", as.integer(digits), "f"), value)
      # A rounding that turns a real number into zero is not a rounding of it. A p-value of
      # 3.2e-9 with digits = 2 was published as "0.00": the emitter printing a number that is
      # not the number, silently. An explicit display is checked against its value; a derived
      # one was checked against nothing.
      if (value != 0 && as.numeric(shown) == 0) {
        stop(
          key, ": rounding ", format(value), " to ", as.integer(digits),
          " decimal place(s) gives '", shown, "', which is not this number. Say what the ",
          "paper should print: display = '<0.001' for a value too small to state, or ",
          "display = '3.2 x 10^-9' for one worth stating precisely - both are checked ",
          "against the value",
          call. = FALSE
        )
      }
      return(shown)
    }
    if (is.integer(value) || (is.finite(value) && value == round(value) && abs(value) < 1e15)) {
      return(format(value, scientific = FALSE, trim = TRUE))
    }
    stop(
      key, ": a non-integer number needs `display` or `digits` so that every place it is ",
      "quoted rounds it identically",
      call. = FALSE
    )
  }
  stop(key, ": values of this type need an explicit `display`", call. = FALSE)
}

#' Write text with LF endings on every platform
#'
#' `writeLines(x, path)` opens a *text* connection, and on Windows a text connection
#' translates every newline to CRLF. `useBytes = TRUE` does not prevent it — that argument
#' is about encoding, not line endings. So the same analysis run on Windows and on Linux
#' produced byte-different results fragments, and since the guarantee here is a byte digest
#' over the file, a fragment written on one and checked out on the other reported
#' `results-edited` for a file nobody had touched. A binary connection writes what it is
#' given. This matches `newline="\n"` on every writer in the Python package.
#' @noRd
mg_write_lf <- function(text, path) {
  con <- file(path, open = "wb")
  on.exit(close(con), add = TRUE)
  writeLines(text, con, sep = "\n", useBytes = TRUE)
  invisible(path)
}

#' Suffixes an analysis script can have, where a line ending is formatting not substance
#' @noRd
MG_SOURCE_SUFFIXES <- c("py", "r", "rmd", "qmd", "jl", "do", "sas", "sh")

#' Suffixes of DATA an analysis reads, with the same property
#'
#' Mirrors `_DATA_SUFFIXES` in the Python emitter and must stay identical to it. Without this,
#' the digest chain did not survive a git checkout: a project writing CSVs on Windows records
#' CRLF digests, .gitattributes normalises the blob to LF, and a fresh clone then mismatches
#' every declared input on every platform. Anything absent from this list is hashed byte for
#' byte, which is the right default wherever a CR is content.
#' @noRd
MG_DATA_SUFFIXES <- c("csv", "tsv", "psv", "json", "jsonl", "yaml", "yml", "toml",
                      "md", "bib", "xml")

#' The digest of a script, ignoring line endings
#'
#' Mirrors `source_digest` in the Python emitter, and must stay identical to it: an R-written
#' fragment and a Python-written one have to describe the same file the same way. Distinct
#' from the fragment digest, which stays byte-exact on purpose — see `mg_write_lf` above for
#' the sibling problem. Git rewrites line endings on checkout, and CRLF instead of LF cannot
#' change what a script computed; hashing the raw bytes made G1 report `script-newer` for a
#' script nobody had touched.
#' @noRd
mg_digest_in <- function(path, suffixes) {
  suffix <- tolower(tools::file_ext(path))
  raw_bytes <- readBin(path, "raw", file.info(path)$size)

  # UTF-16 is never normalised: 0x0D and 0x0A occur as bytes of ordinary characters there,
  # so rewriting them corrupts text rather than reformatting it. Matches `_is_utf16` on the
  # Python side.
  is_utf16 <- length(raw_bytes) >= 2 &&
    (identical(raw_bytes[1:2], as.raw(c(0xff, 0xfe))) ||
     identical(raw_bytes[1:2], as.raw(c(0xfe, 0xff))))
  if (!(suffix %in% suffixes) || is_utf16) {
    return(digest::digest(file = path, algo = "sha256"))
  }

  # Operated on RAW vectors, not on a string. The previous version called rawToChar first,
  # which R refuses for any file containing an embedded NUL - so an analysis declaring a
  # UTF-16 or NUL-bearing input died inside the emitter with an opaque error, on files that
  # digest::digest(file=) had handled before this function existed. Python returns a digest
  # for those, so the crash was also a parity break.
  #
  # Drop CR before LF, then any surviving lone CR - the same two steps, in the same order, as
  # the Python side. Order matters: dropping every CR first would turn a lone CR into nothing
  # rather than into a newline.
  cr <- as.raw(0x0d)
  lf <- as.raw(0x0a)
  n <- length(raw_bytes)
  if (n > 0L) {
    is_cr <- raw_bytes == cr
    follows_lf <- c(raw_bytes[-1L] == lf, FALSE)
    raw_bytes <- raw_bytes[!(is_cr & follows_lf)]   # CRLF -> LF
    raw_bytes[raw_bytes == cr] <- lf                # lone CR -> LF
  }
  digest::digest(raw_bytes, algo = "sha256", serialize = FALSE)
}

mg_source_digest <- function(path) {
  mg_digest_in(path, MG_SOURCE_SUFFIXES)
}

#' The digest of a lockfile, ignoring line endings whatever its suffix
#'
#' Mirrors `lockfile_digest` in the Python emitter: renv.lock, uv.lock and a requirements file
#' can hold no line end inside a value, and `.lock` and `.txt` name other things too.
#' @noRd
mg_lockfile_digest <- function(path) {
  mg_digest_in(path, tolower(tools::file_ext(path)))
}

#' The digest of a file the analysis READ, ignoring line endings where they are formatting
#'
#' Mirrors `input_digest` in the Python emitter and must stay identical to it. Distinct from
#' the fragment's own digest, which stays byte-exact because it has to be reproducible from
#' any language that can emit results. Nobody reproduces an input; they check it has not
#' changed, and a line ending git rewrote on checkout is not a change.
#' @noRd
mg_input_digest <- function(path) {
  mg_digest_in(path, c(MG_SOURCE_SUFFIXES, MG_DATA_SUFFIXES))
}

#' A path with a leading `~` alone or before a separator as the home folder
#'
#' As `expand_home` in the Python emitter: `~raw` is a name like any other, where
#' `path.expand` may take it for the home of a user named raw (F07 of the Known-gaps triage).
#' @noRd
mg_expand_home <- function(path) {
  separator <- if (.Platform$OS.type == "windows") "^~[/\\\\]" else "^~/"
  if (identical(path, "~") || grepl(separator, path)) path.expand(path) else path
}

#' Whether a path is written from the top of a drive, or of the file system
#' @noRd
mg_path_rooted <- function(path) {
  if (.Platform$OS.type == "windows") grepl("^([A-Za-z]:)?[/\\\\]", path) else startsWith(path, "/")
}

#' Where a file the analysis READ is read
#'
#' As `read_at` in the Python emitter: as written where it is absolute, otherwise from the
#' project root, wherever the analysis runs (F07 of the Known-gaps triage; Basile,
#' 2026-12-14).
#' @noRd
mg_input_full <- function(path, root) {
  path <- mg_expand_home(path)
  if (mg_path_rooted(path)) path else file.path(root, path)
}

#' Why a relative input cannot be recorded from the project root
#'
#' As `clash` in the Python emitter, word for word: where the folder the analysis runs in
#' holds another file under that name, or the only one, the script's own reading of the path
#' opens that one; NULL where it holds none, or the same file.
#' @noRd
mg_input_clash <- function(path, root) {
  given <- mg_expand_home(path)
  if (mg_path_rooted(given)) return(NULL)
  here <- file.path(getwd(), given)
  there <- file.path(root, given)
  if (!file.exists(here)) return(NULL)
  same <- function(a, b) {
    a <- normalizePath(a, winslash = "/", mustWork = FALSE)
    b <- normalizePath(b, winslash = "/", mustWork = FALSE)
    if (.Platform$OS.type == "windows") tolower(a) == tolower(b) else a == b
  }
  if (file.exists(there) && same(here, there)) return(NULL)
  named <- gsub("\\", "/", given, fixed = TRUE)
  native <- function(text) if (.Platform$OS.type == "windows") gsub("/", "\\", text, fixed = TRUE) else text
  if (file.exists(there)) {
    at_root <- native(there)
    held <- "another file of that name"
  } else {
    at_root <- paste0("where there is no ", named)
    held <- "one"
  }
  paste0(named, ": the emitter reads a relative path from the project root, ", at_root,
         ", and the folder the analysis runs in holds ", held, ", ", native(here),
         ", which the script's own reading of the path opens. Run the analysis from the ",
         "project root, or give the path in full")
}

#' A path with the names up to its last ".." resolved as the system resolves them
#'
#' As `as_the_system_reads` in the Python emitter: on Linux and macOS `a/link/..` is the
#' folder above the link's target, and the names after the last ".." are kept, so that a
#' file that is itself a link keeps its own name. Windows collapses ".." as text before it
#' follows a link, and the path is kept.
#' @noRd
mg_as_the_system_reads <- function(path) {
  if (.Platform$OS.type == "windows") return(path)
  parts <- strsplit(path, "/", fixed = TRUE)[[1]]
  dots <- which(parts == "..")
  if (length(dots) == 0) return(path)
  last <- max(dots)
  prefix <- paste(parts[seq_len(last)], collapse = "/")
  rest <- parts[seq_along(parts) > last]
  paste(c(normalizePath(prefix, mustWork = FALSE), rest), collapse = "/")
}

#' A recorded path inside the project, each name as its folder lists it
#'
#' As `in_disk_case` in the Python emitter: a name the folder lists as written is kept; one it
#' lists once in other capitals takes the folder's spelling; from the first it lists in
#' neither way, the rest is kept as written. Nothing changes where the path as written names
#' no file, as on a system that tells case apart.
#' @noRd
mg_in_disk_case <- function(recorded, root) {
  full <- file.path(root, recorded)
  linked <- !is.na(Sys.readlink(full)) && nzchar(Sys.readlink(full))
  if (recorded %in% c("", ".") || !(file.exists(full) || linked)) return(recorded)
  names <- strsplit(recorded, "/", fixed = TRUE)[[1]]
  folder <- root
  for (at in seq_along(names)) {
    listed <- list.files(folder, all.files = TRUE, no.. = TRUE)
    if (!(names[[at]] %in% listed)) {
      others <- listed[tolower(listed) == tolower(names[[at]])]
      if (length(others) != 1L) return(recorded)
      names[[at]] <- others
    }
    folder <- file.path(folder, names[[at]])
  }
  paste(names, collapse = "/")
}

#' The path a file the analysis READ is recorded under
#'
#' Mirrors `recorded_path` in the Python emitter and must stay identical to it: the path
#' from the project root, with "." and ".." collapsed as the system reads them, so that one
#' file spelt two ways is one input (the review of 76880fc3, #392), in the case its folders
#' list it (F07 of the Known-gaps triage). Unlike `normalizePath`, it follows no link after
#' the last "..": a git-annex input is a link into .git/annex, and its own path is the one
#' that names it. Where the path as written leaves the project, as one written through a link
#' to it does (a home folder that is a link, on a cluster), the folder it is in is resolved,
#' as the root is, and the name kept (round 1 of #409). `path` is where the file is read,
#' `mg_input_full`'s.
#' @noRd
mg_input_path <- function(path, root) {
  path <- mg_as_the_system_reads(mg_expand_home(path))
  recorded <- mg_path_from(path, root)
  if (mg_path_outside(recorded)) {
    folder <- normalizePath(dirname(path), winslash = "/", mustWork = FALSE)
    inside <- mg_path_from(paste0(folder, "/", basename(path)), root)
    if (mg_path_outside(inside)) return(recorded)
    recorded <- inside
  }
  mg_in_disk_case(recorded, root)
}

#' Whether a recorded path is outside the project: above it, or on another drive
#'
#' As `_outside` in the Python emitter.
#' @noRd
mg_path_outside <- function(recorded) {
  recorded == ".." || startsWith(recorded, "../") || startsWith(recorded, "/") ||
    substr(recorded, 2, 2) == ":"
}

#' A path from the project root, with "." and ".." collapsed as text
#'
#' As `_from_root` in the Python emitter, `os.path.relpath` of `os.path.normpath`: on
#' Windows the drive and the names compare in any case, and a path on another drive than
#' the project is kept whole.
#' @noRd
mg_path_from <- function(path, root) {
  windows <- .Platform$OS.type == "windows"
  same <- function(a, b) if (windows) tolower(a) == tolower(b) else a == b
  split <- function(text) {
    if (windows) text <- gsub("\\", "/", text, fixed = TRUE)
    drive <- if (windows) regmatches(text, regexpr("^([A-Za-z]:|//[^/]+/[^/]+)", text)) else ""
    if (length(drive) == 0) drive <- ""
    rest <- substring(text, nchar(drive) + 1L)
    list(drive = drive, rooted = startsWith(rest, "/"),
         names = strsplit(rest, "/", fixed = TRUE)[[1]])
  }
  # As `os.path.normpath` collapses a rooted path: a ".." at the top goes nowhere.
  collapse <- function(names) {
    kept <- character()
    for (name in names) {
      if (name %in% c("", ".")) next
      kept <- if (name == "..") head(kept, -1L) else c(kept, name)
    }
    kept
  }
  home <- split(root)
  given <- split(path)
  if (!given$rooted) {
    here <- split(normalizePath(getwd(), winslash = "/"))
    given <- list(drive = here$drive, names = c(here$names, given$names))
  } else if (!nzchar(given$drive)) {
    given$drive <- home$drive
  }
  base <- collapse(home$names)
  target <- collapse(given$names)
  if (!same(given$drive, home$drive)) {
    return(paste0(given$drive, "/", paste(target, collapse = "/")))
  }
  shared <- 0L
  while (shared < min(length(target), length(base)) &&
         same(target[shared + 1L], base[shared + 1L])) {
    shared <- shared + 1L
  }
  names <- c(rep("..", length(base) - shared), target[seq_along(target) > shared])
  if (length(names) == 0) "." else paste(names, collapse = "/")
}

#' The exponent a display carries, whichever of its two spellings was used
#'
#' Mirrors `_exponent_of` in the Python emitter. "10^-9" and "10⁻⁹" are the same exponent,
#' and a display written either way has to compare against the same number.
#' @noRd
mg_exponent <- function(plain, superscript) {
  if (nzchar(plain)) {
    return(plain)
  }
  if (!nzchar(superscript)) {
    return("")
  }
  from <- strsplit("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺−", "")[[1]]
  to <- strsplit("0123456789-+-", "")[[1]]
  out <- strsplit(superscript, "")[[1]]
  matched <- match(out, from)
  out[!is.na(matched)] <- to[matched[!is.na(matched)]]
  paste(out, collapse = "")
}

#' The key fragment naming a second interval
#'
#' Mirrors `_level_slug` in the Python emitter, and must keep mirroring it: the same call in
#' either language has to produce the same keys, or a manuscript's bindings depend on which
#' language the analysis was written in. "90%" -> "90", "95% CrI" -> "95cri".
#' @noRd
mg_level_slug <- function(level) {
  slug <- tolower(gsub("[^0-9A-Za-z]", "", level))
  if (!nzchar(slug)) {
    stop(
      "level '", level, "' has no letters or digits to name a key with; use something ",
      "like '90%' or '95% CrI'",
      call. = FALSE
    )
  }
  slug
}

#' A cell that is a number written as text
#'
#' Mirrors `_NUMERIC_TEXT` in the Python emitter. This is the shape that used to slip
#' through there: `as.character()` accepted it, nothing compared it to anything, and a
#' hand-typed table number was indistinguishable from a computed one.
#' @noRd
mg_numeric_text <- function(text) {
  grepl("^\\s*[-+−]?[\\d,   ]*\\d(?:[.,]\\d+)?\\s*%?\\s*$", text, perl = TRUE) &&
    grepl("\\d", text)
}

#' Split a `{}` template into its literal pieces
#'
#' R has no `str.format`, so the same convention is implemented here rather than borrowing
#' a different one: a template written for one emitter has to mean the same in the other.
#' @noRd
mg_template_pieces <- function(template) {
  strsplit(template, "{}", fixed = TRUE)[[1]] -> pieces
  # strsplit drops a trailing empty piece; the count has to match the placeholders.
  wanted <- lengths(regmatches(template, gregexpr("{}", template, fixed = TRUE)))[[1]] + 1L
  length(pieces) <- wanted
  pieces[is.na(pieces)] <- ""
  pieces
}

#' A table cell composed from numbers
#'
#' `"77 (12.3)"` and `paste0(n, " (", pct, ")")` are the same string by the time `table()`
#' sees them, so no check can tell a computed cell from a typed one. The difference has to
#' be made at the API: hand over the numbers and a template, and the emitter formats them.
#'
#' Each part is a number, `list(number, digits)` when it needs rounding, or
#' `list(number, "<0.001")` when the number is not written as itself — the same three forms
#' the Python emitter takes, because a results fragment is a cross-language contract.
#'
#' @param template Text with `{}` where each number goes.
#' @param ... The numbers, in order.
#' @return An object `mg_table()` recognises as a composed cell.
#' @export
mg_cell <- function(template, ...) {
  parts <- list(...)
  pieces <- mg_template_pieces(template)
  if (length(pieces) != length(parts) + 1L) {
    stop(
      "cell template '", template, "' has ", length(pieces) - 1L, " placeholder(s) but ",
      length(parts), " value(s) were given",
      call. = FALSE
    )
  }
  structure(
    list(template = template, parts = parts, pieces = pieces),
    class = "mg_composed"
  )
}

#' Text the emitter itself assembled from structured data
#'
#' Mirrors `Verbatim` in the Python emitter: the one thing a cell can be that is neither a
#' number nor prose from the script. `code_list()` builds these by joining a list of codes it
#' was handed, so the cell is emitter output and carries the same exemption as a composed
#' cell. Not exported, which is what stops it becoming a way to type anything into a table.
#' @noRd
mg_verbatim <- function(text) structure(list(text = text), class = "mg_verbatim")

# What git, run at `root`, is given before a command of ours. The file system monitor is
# turned off for the call, as in Python: git waits for the one it starts.
mg_git_args <- function(root, args) c("-c", "core.fsmonitor=false", "-C", shQuote(root), args)

# What git prints, "" where it prints nothing, or NULL where it failed or could not be run:
# NULL is never to be read as an empty answer.
mg_git <- function(root, args) {
  out <- tryCatch(
    suppressWarnings(system2("git", mg_git_args(root, args), stdout = TRUE, stderr = FALSE)),
    error = function(e) NULL
  )
  # What a failing git printed is no answer, as Python's `_git` reads it: in a repository
  # with no commit yet, `rev-parse HEAD` prints `HEAD` and fails.
  status <- attr(out, "status")
  if (is.null(out) || (!is.null(status) && status != 0)) return(NULL)
  # git writes names in UTF-8 whatever R's locale is. A byte that is no UTF-8 is replaced by
  # U+FFFD, as in Python, which writes one for a character cut short where this writes one for
  # each of its bytes. It is given as bytes: a locale that is not UTF-8 would respell it.
  replacement <- rawToChar(as.raw(c(0xef, 0xbf, 0xbd)))
  out <- iconv(out, "UTF-8", "UTF-8", sub = replacement)
  trimws(paste(out, collapse = "\n"))
}

# The commit checked out at `root`, whether anything in the tree differs from it, and the
# branch, as Python's `vcs_of` gives them: an empty list where `root` is in no repository or
# git cannot be run, and no `dirty` where git did not say what differs.
mg_vcs <- function(root) {
  vcs <- list()
  sha <- mg_git(root, c("rev-parse", "HEAD"))
  if (is.null(sha) || !nzchar(sha)) return(vcs)
  vcs$sha <- sha
  changed <- mg_git(root, c("status", "--porcelain"))
  if (!is.null(changed)) vcs$dirty <- nzchar(changed)
  branch <- mg_git(root, c("rev-parse", "--abbrev-ref", "HEAD"))
  if (!is.null(branch) && nzchar(branch)) vcs$branch <- branch
  vcs
}

# Whether the value `parameter(key, ...)` hands back is read again by the script, after
# the Python emitter's `parameter_read`. FALSE when the call is a statement of its own or
# assigns a name no other line reads; TRUE when the name is read, or when the call sits inside
# a larger expression. NULL when the script cannot be parsed, the call is not found, or the
# value goes somewhere this does not follow: a list or an environment, or out of a block as
# its last expression. A name read again is all this establishes.
# Looser than the Python rule, and DESIGN.md says so: the name is looked for as a symbol
# anywhere in the file and not in the scope that assigned it, and a call with no braces
# round it, after `if (x)`, sits inside a larger expression.
mg_parameter_read <- function(path, key) {
  parsed <- tryCatch(parse(path, keep.source = TRUE), error = function(e) NULL)
  if (is.null(parsed)) return(NULL)
  pd <- utils::getParseData(parsed)
  if (is.null(pd) || nrow(pd) == 0) return(NULL)
  pd <- pd[order(pd$line1, pd$col1), , drop = FALSE]
  parent_of <- function(id) pd$parent[pd$id == id]
  children <- function(id) pd[pd$parent == id, , drop = FALSE]
  quoted <- c(sprintf('"%s"', key), sprintf("'%s'", key))
  calls <- integer()
  for (symbol in pd$id[pd$token == "SYMBOL_FUNCTION_CALL" & pd$text == "parameter"]) {
    call <- parent_of(parent_of(symbol))
    strings <- pd$id[pd$token == "STR_CONST" & pd$text %in% quoted]
    if (any(vapply(strings, function(s) parent_of(parent_of(s)) == call, logical(1)))) {
      calls <- c(calls, call)
    }
  }
  if (length(calls) != 1) return(NULL)
  call <- calls[[1]]
  around <- parent_of(call)
  if (around == 0) return(FALSE)
  siblings <- children(around)
  if ("'{'" %in% siblings$token) {
    # The last expression of a block is its value, which a function returns. A comment is
    # a row of the block too: one typed after the last expression made it not the last, and
    # a parameter a function returns was recorded as never read.
    exprs <- siblings$id[!siblings$terminal]
    return(if (utils::tail(exprs, 1) == call) NULL else FALSE)
  }
  arrows <- c("LEFT_ASSIGN", "EQ_ASSIGN", "RIGHT_ASSIGN")
  if (!any(siblings$token %in% arrows)) return(TRUE)
  exprs <- siblings$id[!siblings$terminal]
  rightwards <- "RIGHT_ASSIGN" %in% siblings$token
  value <- if (rightwards) exprs[[1]] else utils::tail(exprs, 1)
  if (value != call) return(TRUE)
  target <- if (rightwards) utils::tail(exprs, 1) else exprs[[1]]
  name <- children(target)
  if (nrow(name) != 1 || name$token != "SYMBOL") return(NULL)
  any(pd$token == "SYMBOL" & pd$text == name$text & pd$id != name$id)
}

# The first and last line of the code `step(name, { ... })` runs, read from the script as
# `mg_parameter_read` reads it: the expressions inside the braces, or the expression given.
# NULL when the script cannot be parsed or the call is not found once.
mg_step_lines <- function(path, name) {
  parsed <- tryCatch(parse(path, keep.source = TRUE), error = function(e) NULL)
  if (is.null(parsed)) return(NULL)
  pd <- utils::getParseData(parsed)
  if (is.null(pd) || nrow(pd) == 0) return(NULL)
  parent_of <- function(id) pd$parent[pd$id == id]
  quoted <- c(sprintf('"%s"', name), sprintf("'%s'", name))
  calls <- integer()
  for (symbol in pd$id[pd$token == "SYMBOL_FUNCTION_CALL" & pd$text == "step"]) {
    call <- parent_of(parent_of(symbol))
    strings <- pd$id[pd$token == "STR_CONST" & pd$text %in% quoted]
    if (any(vapply(strings, function(s) parent_of(parent_of(s)) == call, logical(1)))) {
      calls <- c(calls, call)
    }
  }
  if (length(calls) != 1) return(NULL)
  arguments <- pd[pd$parent == calls[[1]] & pd$token == "expr", , drop = FALSE]
  block <- arguments[order(arguments$line1, arguments$col1), , drop = FALSE]
  block <- block[nrow(block), , drop = FALSE]
  inside <- pd[pd$parent == block$id & !pd$terminal, , drop = FALSE]
  if (nrow(inside) > 0 && any(pd$parent == block$id & pd$token == "'{'")) {
    return(c(min(inside$line1), max(inside$line2)))
  }
  c(block$line1, block$line2)
}

# The code a step runs, and the functions it calls that the analysis defined itself (not a
# package's), followed through the functions they call, mirroring the Python `step_code`.
# Read as code, by deparsing: a comment or a re-wrapped line changes nothing.
mg_step_code <- function(expr, env) {
  follows <- character()
  waiting <- list(expr)
  while (length(waiting) > 0) {
    names <- all.names(waiting[[1]])
    waiting <- waiting[-1]
    for (n in setdiff(unique(names), follows)) {
      f <- get0(n, envir = env, mode = "function")
      if (is.null(f) || !is.function(f) || is.primitive(f)) next
      home <- environment(f)
      if (is.null(home) || isNamespace(home) || identical(home, baseenv())) next
      follows <- c(follows, n)
      waiting <- c(waiting, list(body(f)))
    }
  }
  follows <- sort(follows, method = "radix")
  shown <- function(x) paste(deparse(x, width.cutoff = 500L), collapse = "\n")
  text <- paste(c(shown(expr), vapply(follows, function(n) {
    paste0(n, " <- ", shown(get0(n, envir = env, mode = "function")))
  }, character(1))), collapse = "\n")
  list(digest = digest::digest(text, algo = "sha256", serialize = FALSE), follows = follows)
}

# What a variable can be meant to be, as the Python emitter has it.
mg_variable_kinds <- c("binary", "categorical", "ordinal", "continuous", "count")

# What the data hold of a variable: levels (where few), distinct values, missing. Sorted in
# code-point order, as Python sorts, whatever the locale.
mg_observed <- function(values, kind) {
  present <- unique(as.character(values[!is.na(values)]))
  present <- sort(present, method = "radix")
  out <- list(distinct = length(present), missing = sum(is.na(values)))
  if (kind %in% c("binary", "categorical", "ordinal") || length(present) <= 50) {
    out$levels <- I(present)
  }
  out
}

# The columns of the data a fit was made on, or NULL where there are none to name: a fit made
# from vectors in the environment, or on data that is no data frame or list. A glm keeps its
# data. An lm keeps only the call, so its `data` is read again where the formula was made.
mg_fit_columns <- function(fit) {
  data <- fit[["data"]]
  if (is.null(data) && !is.null(fit$call$data)) {
    data <- tryCatch(eval(fit$call$data, environment(stats::formula(fit))),
                     error = function(e) NULL)
  }
  if (is.list(data) && !is.null(names(data))) names(data) else NULL
}

# The data's columns an expression of a formula reads, as the Python emitter's
# `_variables_in` has them: `splines::ns(age, knots = knots)` reads age, and `knots` is an
# object of the script. Every name, as before, where the fit has no columns to compare with.
mg_variables_in <- function(expression, columns) {
  read <- all.vars(expression)
  if (is.null(columns)) read else read[read %in% columns]
}

# Whether an expression of a formula is a comparison, as the Python emitter's
# `_is_comparison` has it: known by its syntax, at the top of the expression, bare, in
# brackets or inside `I()`, and the negation of one. `factor(stage == "IV")` and
# `ifelse(age > 65, 1, 0)` are not: what the call around the comparison makes of it is not
# known from the syntax.
mg_is_comparison <- function(expression) {
  if (!is.call(expression) || !is.name(expression[[1]])) return(FALSE)
  called <- as.character(expression[[1]])
  if (called %in% c("==", "!=", "<", "<=", ">", ">=", "%in%")) return(length(expression) == 3)
  if (called %in% c("I", "(", "!")) {
    return(length(expression) == 2 && mg_is_comparison(expression[[2]]))
  }
  FALSE
}

# For a binomial fit, the events of each row and, for grouped data, the trials in all; NULL
# where neither can be read exactly. Grouped data are a response of two columns,
# `cbind(events, failures)`, read as the table holds them, or a proportion, whose trials R
# defines the prior weights to be. A proportion whose events or trials are not whole numbers
# is not a table of counts, and no events are recorded for it. The test is the one
# `binomial()` warns by.
mg_successes <- function(fit, frame) {
  response <- stats::model.response(frame)
  if (is.matrix(response) && ncol(response) == 2) {
    return(list(rows = response[, 1], trials = sum(response)))
  }
  y <- fit$y
  if (is.null(y)) return(NULL)  # fitted with y = FALSE: the fit kept no outcome to count
  if (all(y %in% c(0, 1))) return(list(rows = y, trials = NULL))
  weights <- fit$prior.weights
  whole <- function(v) all(abs(v - round(v)) <= 0.001)
  if (!whole(weights) || !whole(y * weights)) return(NULL)
  list(rows = round(y * weights), trials = sum(round(weights)))
}

# How many distinct values of `unit` the rows the model used hold, mirroring the Python
# emitter's `_units`. A glm keeps its data; an lm does not, and its data is found where the
# call names it. The rows used are the model frame's, `subset=` and the rows dropped for
# missing values both left out; a row with no unit is refused, as in Python.
mg_fit_units <- function(fit, unit) {
  data <- fit$data
  if (!is.data.frame(data)) {
    data <- tryCatch(
      eval(fit$call$data, environment(stats::formula(fit))),
      error = function(e) NULL
    )
  }
  if (!is.data.frame(data) || !(unit %in% names(data))) {
    stop("model: unit ", unit, " is not a column of the data the model was fitted on",
         call. = FALSE)
  }
  data <- as.data.frame(data)
  # Matched exactly: `[` takes a row name by its start where nothing equals it, so an lm's
  # data changed after the fit gave another row's unit, or a missing one (round 2 of #268).
  at <- match(rownames(stats::model.frame(fit)), rownames(data))
  if (anyNA(at)) {
    stop("model: ", sum(is.na(at)), " of the rows the model used are not in the data its ",
         "call names, which has changed since the fit; emit the model before changing its ",
         "data", call. = FALSE)
  }
  values <- data[at, unit, drop = TRUE]
  if (anyNA(values)) {
    stop("model: unit ", unit, " is missing in ", sum(is.na(values)), " of the rows the ",
         "model used, so how many units they hold cannot be counted", call. = FALSE)
  }
  list(column = unit, units = length(unique(values)))
}

# The model card of an lm or glm fit, read from the fit, mirroring the Python emitter's
# `read_statsmodels`. Facts only; the name a model goes by is derived when results are read.
# Whatever inherits from lm is read, so a fit built on glm (`MASS::glm.nb`) is too, with the
# family it gives itself, which the list of models may have no entry for.
mg_read_fit <- function(fit, unit = NULL) {
  if (!inherits(fit, "lm")) {
    stop("model: only lm and glm fits, and fits that inherit from them, are read, so the ",
         "terms cannot be read from this one", call. = FALSE)
  }
  tt <- stats::terms(fit)
  engine <- list(language = "R", package = "stats", class = class(fit)[[1]])
  if (inherits(fit, "glm")) {
    engine$family <- fit$family$family
    engine$link <- fit$family$link
  }
  factors <- attr(tt, "factors")
  xlevels <- fit$xlevels
  contrasts <- fit$contrasts
  binary <- identical(engine$family, "binomial")
  frame <- stats::model.frame(fit)
  columns <- mg_fit_columns(fit)
  counted <- if (binary) mg_successes(fit, frame) else NULL
  terms <- list()
  events_by_level <- list()
  for (label in attr(tt, "term.labels")) {
    used <- rownames(factors)[factors[, label] != 0]
    entered <- lapply(used, function(expression) {
      parsed <- str2lang(expression)
      record <- list(expression = expression, variables = I(mg_variables_in(parsed, columns)))
      if (!is.null(xlevels[[expression]])) {
        record$as <- "categorical"
        record$levels <- I(as.character(xlevels[[expression]]))
        coding <- contrasts[[expression]]
        if (is.null(coding) || identical(coding, "contr.treatment")) {
          record$reference <- as.character(xlevels[[expression]][[1]])
        }
      } else {
        record$as <- "numerical"
      }
      if (mg_is_comparison(parsed)) record$comparison <- TRUE
      record
    })
    if (!is.null(counted) && length(used) == 1 && !is.null(xlevels[[used[[1]]]])) {
      levels <- as.character(xlevels[[used[[1]]]])
      at <- factor(as.character(frame[[used[[1]]]]), levels = levels)
      sums <- tapply(counted$rows, at, sum)
      sums[is.na(sums)] <- 0
      for (variable in mg_variables_in(str2lang(used[[1]]), columns)) {
        events_by_level[[variable]] <- as.list(stats::setNames(as.integer(sums), levels))
      }
    }
    terms[[length(terms) + 1]] <- list(term = label, entered = entered)
  }
  left <- stats::formula(fit)[[2]]
  outcome <- list(
    expression = paste(deparse(left), collapse = " "),
    variables = I(mg_variables_in(left, columns))
  )
  if (mg_is_comparison(left)) outcome$comparison <- TRUE
  dropped <- length(fit$na.action)
  card <- list(
    engine = engine,
    formula = paste(deparse(stats::formula(fit)), collapse = " "),
    outcome = outcome,
    terms = terms,
    parameters = length(stats::coef(fit)) - attr(tt, "intercept"),
    n_input = stats::nobs(fit) + dropped,
    n_used = stats::nobs(fit),
    n_dropped = dropped,
    converged = if (inherits(fit, "glm")) isTRUE(fit$converged) else TRUE,
    # An lm or a glm keeps the standard errors its own model gives; sandwich estimators are
    # computed beside the fit, and nothing in it says so.
    covariance = "model-based",
    # The rows the fit used, by their labels, mirroring the Python `rows_digest`.
    rows_sha256 = digest::digest(paste(rownames(stats::model.frame(fit)), collapse = "\n"),
                                 algo = "sha256", serialize = FALSE)
  )
  # An offset in the formula or given as `offset =`, where it differs between rows: a constant
  # one is the intercept's and makes no rate, as in Python (round 2 of #289).
  offset <- stats::model.offset(stats::model.frame(fit))
  if (!is.null(offset) && length(unique(offset)) > 1) card$offset <- TRUE
  if (!is.null(unit)) card$unit <- mg_fit_units(fit, unit)
  if (!is.null(counted)) {
    card$events <- as.integer(sum(counted$rows))
    if (!is.null(counted$trials)) card$trials <- as.integer(counted$trials)
    if (length(events_by_level) > 0) card$events_by_level <- events_by_level
  }
  card
}

# The MedDRA version `meddra_release.asc` states: the first `$`-separated field of its
# first line that is not blank, mirroring the Python `_meddra_release`. A file that does
# not open with a version is refused rather than read as one.
mg_meddra_release <- function(path) {
  lines <- readLines(path, warn = FALSE, encoding = "UTF-8")
  lines <- sub("^\ufeff", "", lines)
  line <- lines[nzchar(trimws(lines))][1]
  if (is.na(line)) line <- ""
  version <- trimws(strsplit(line, "$", fixed = TRUE)[[1]][1])
  if (is.na(version) || !grepl("^[0-9]+(\\.[0-9]+)?$", version)) {
    stop(basename(path), ": its first line, ", substr(line, 1, 40),
         ", does not open with a MedDRA version", call. = FALSE)
  }
  version
}

# Dates the analysis states about its data, mirroring the Python `dates` module: ISO 8601 to
# a year, a month or a day, each a span of days; printed in the English the paper declares,
# and a display written by hand held to its date. Month names are written out: `month.name`
# is English in every locale, and spelt here so that the two languages read one list.
MG_MONTHS <- c("January", "February", "March", "April", "May", "June", "July", "August",
               "September", "October", "November", "December")

# A date as a year, a month and a day, NA where it is not stated, or NULL where there is no
# such day: 2023-02-30, or month 13.
mg_dated <- function(year, month, day) {
  if (is.na(year) || year < 1L) return(NULL)
  if (!is.na(month) && (month < 1L || month > 12L)) return(NULL)
  if (!is.na(day)) {
    if (is.na(month)) return(NULL)
    # With its format, an impossible day is NA; without one, as.Date stops.
    on <- as.Date(sprintf("%04d-%02d-%02d", year, month, day), format = "%Y-%m-%d")
    if (is.na(on) || as.integer(format(on, "%d")) != day) return(NULL)
  }
  list(year = as.integer(year), month = as.integer(month), day = as.integer(day))
}

# `text` as an ISO 8601 date to a year, a month or a day, or NULL, as Python's `parse_iso`.
mg_iso_date <- function(text) {
  if (!is.character(text) || length(text) != 1 || is.na(text)) return(NULL)
  plain <- trimws(text)
  parts <- regmatches(plain, regexec("^([0-9]{4})(?:-([0-9]{2})(?:-([0-9]{2}))?)?$", plain,
                                     perl = TRUE))[[1]]
  if (length(parts) == 0) return(NULL)
  part <- function(i) if (nzchar(parts[i])) as.integer(parts[i]) else NA_integer_
  mg_dated(part(2), part(3), part(4))
}

mg_date_first <- function(dated) {
  as.Date(sprintf("%04d-%02d-%02d", dated$year, if (is.na(dated$month)) 1L else dated$month,
                  if (is.na(dated$day)) 1L else dated$day))
}

mg_date_last <- function(dated) {
  if (!is.na(dated$day)) return(mg_date_first(dated))
  month <- if (is.na(dated$month)) 12L else dated$month
  following <- if (month == 12L) sprintf("%04d-01-01", dated$year + 1L) else
    sprintf("%04d-%02d-01", dated$year, month + 1L)
  as.Date(following) - 1
}

mg_date_iso <- function(dated) {
  if (!is.na(dated$day)) return(sprintf("%04d-%02d-%02d", dated$year, dated$month, dated$day))
  if (!is.na(dated$month)) return(sprintf("%04d-%02d", dated$year, dated$month))
  sprintf("%04d", dated$year)
}

mg_date_precision <- function(dated) {
  if (!is.na(dated$day)) "day" else if (!is.na(dated$month)) "month" else "year"
}

# How the paper prints the date, as Python's `written`: "1 March 2024" or "March 1, 2024",
# "March 2024", "2024".
mg_date_written <- function(dated, english) {
  if (is.na(dated$month)) return(as.character(dated$year))
  month <- MG_MONTHS[dated$month]
  if (is.na(dated$day)) return(paste(month, dated$year))
  if (identical(english, "en-US")) return(paste0(month, " ", dated$day, ", ", dated$year))
  paste(dated$day, month, dated$year)
}

# Every date a display can be read as, as Python's `readings`: read whole; a date in
# figures with the day and the month apart is read both ways, the year first one way.
mg_readings <- function(text) {
  plain <- gsub("[[:space:]]+", " ", trimws(gsub("\u00a0", " ", text, fixed = TRUE)))
  iso <- mg_iso_date(plain)
  if (!is.null(iso)) return(list(iso))
  words <- mg_read_words(plain)
  if (!is.null(words)) return(if (isFALSE(words)) list() else list(words))
  parts <- regmatches(plain, regexec("^([0-9]{1,4})([/.-])([0-9]{1,2})\\2([0-9]{1,4})$",
                                     plain, perl = TRUE))[[1]]
  if (length(parts) == 0) return(list())
  first <- parts[2]
  middle <- parts[4]
  last <- parts[5]
  orders <- list()
  if (nchar(first) == 4) {
    orders <- list(c(first, middle, last))
  } else if (nchar(last) == 4) {
    orders <- list(c(last, middle, first), c(last, first, middle))
  }
  found <- list()
  for (order in orders) {
    dated <- mg_dated(as.integer(order[1]), as.integer(order[2]), as.integer(order[3]))
    if (!is.null(dated) && !any(vapply(found, identical, logical(1), dated))) {
      found[[length(found) + 1]] <- dated
    }
  }
  found
}

# The first date a display can be read as, or NULL, as Python's `read_written`.
mg_read_written <- function(text) {
  found <- mg_readings(text)
  if (length(found) == 0) NULL else found[[1]]
}

# A display written in words, "1 March 2024", "March 1, 2024" or "March 2024": its date,
# FALSE where it is written so and is no date ("31 April 2024"), NULL where it is not.
mg_read_words <- function(plain) {
  names_ <- tolower(MG_MONTHS)
  month_of <- function(name) {
    hit <- match(tolower(name), c(names_, substr(names_, 1, 3), "sept"))
    if (is.na(hit)) NA_integer_ else c(1:12, 1:12, 9L)[hit]
  }
  month <- "([A-Za-z]{3,9})\\.?"
  day <- "([0-9]{1,2})(?:st|nd|rd|th)?"
  year <- "([0-9]{4})"
  forms <- list(
    dmy = paste0("^", day, " ", month, ",? ", year, "$"),
    mdy = paste0("^", month, " ", day, ",? ", year, "$"),
    my = paste0("^", month, ",? ", year, "$"),
    # strftime's "%d-%b-%Y" and SAS's DATE9 (round 2 of #392): "31-Dec-2023", "31DEC2023".
    dmy = paste0("^([0-9]{1,2})-?([A-Za-z]{3,9})-?", year, "$")
  )
  for (at in seq_along(forms)) {
    order <- names(forms)[at]
    parts <- regmatches(plain, regexec(forms[[at]], plain, perl = TRUE))[[1]]
    if (length(parts) == 0) next
    stated <- switch(order,
      dmy = list(day = parts[2], name = parts[3], year = parts[4]),
      mdy = list(day = parts[3], name = parts[2], year = parts[4]),
      my = list(day = NA, name = parts[2], year = parts[3])
    )
    number <- month_of(stated$name)
    if (is.na(number)) return(FALSE)
    dated <- mg_dated(as.integer(stated$year), number, as.integer(stated$day))
    return(if (is.null(dated)) FALSE else dated)
  }
  NULL
}

# What is wrong with `display` as the display of the ISO date `value`, or NULL, as Python's
# `display_problem`: the date itself or a coarser statement of it.
mg_date_display_problem <- function(value, display) {
  dated <- mg_iso_date(value)
  if (is.null(dated) || identical(display, value)) return(NULL)
  shown <- mg_readings(display)
  # Only a day is a date beyond doubt: "2010-12" is also a period written short.
  if (length(shown) == 0 && mg_date_precision(dated) != "day") return(NULL)
  if (length(shown) == 0) {
    return(paste0("display '", display, "' is not a date, and the value is the date ",
                  mg_date_iso(dated), ". Write the date alone, \"",
                  mg_date_written(dated, "en-GB"), "\" or \"",
                  mg_date_written(dated, "en-US"), "\", and the words around it in the text"))
  }
  levels <- c("year", "month", "day")
  coarse <- Filter(function(s) {
    match(mg_date_precision(s), levels) <= match(mg_date_precision(dated), levels)
  }, shown)
  if (length(coarse) == 0) {
    return(paste0("display '", display, "' names a ", mg_date_precision(shown[[1]]),
                  ", and the value is the ", mg_date_precision(dated), " ", mg_date_iso(dated),
                  ": a display may state a date less precisely, never more"))
  }
  within <- vapply(coarse, function(s) {
    mg_date_first(s) <= mg_date_first(dated) && mg_date_last(dated) <= mg_date_last(s)
  }, logical(1))
  if (!any(within)) {
    return(paste0("display '", display, "' is ", mg_date_iso(coarse[[1]]),
                  ", and the value is ", mg_date_iso(dated)))
  }
  NULL
}

# The English paper.yaml declares, read from its own line, and NA where none is: the emitter
# reads no YAML. A date is then printed day, month, year. As Python's `_english`.
mg_english <- function(project_root) {
  paper <- file.path(project_root, "paper.yaml")
  if (!file.exists(paper)) return(NA_character_)
  lines <- readLines(paper, warn = FALSE, encoding = "UTF-8")
  found <- regmatches(lines, regexec(
    "^english_variant:[[:space:]]*[\"']?(en-GB|en-US)[\"']?[[:space:]]*(#.*)?$", lines))
  found <- Filter(length, found)
  if (length(found) == 0) NA_character_ else found[[1]][2]
}

# The digest that identifies a dataset, as Python's `dataset_digest`: one file's own, or the
# SHA-256 of "<digest>  <path>\n" for each file, in the order of their paths as bytes compare.
mg_dataset_digest <- function(paths, digests) {
  if (length(paths) == 1) return(digests[1])
  in_order <- order(paths, method = "radix")
  lines <- paste0(digests[in_order], "  ", paths[in_order], "\n", collapse = "")
  digest::digest(charToRaw(enc2utf8(lines)), algo = "sha256", serialize = FALSE)
}

# The pin, checked against the files' digests, or the refusal that says what to pin, as
# Python's `pin_of`.
mg_pin <- function(name, fingerprint, whole, accepted, what, extracted) {
  proposal <- paste0("fingerprint = \"", substr(whole, 1, 16), "\"")
  if (is.null(fingerprint)) {
    stop("dataset ", name, ": pin the extraction to its data, ", proposal, ", the digest of ",
         what, " as it is now. The pin is what makes a new extraction need a new date",
         call. = FALSE)
  }
  if (!is.character(fingerprint) || length(fingerprint) != 1 || is.na(fingerprint)) {
    stop("dataset ", name, ": the fingerprint is text, ", proposal, call. = FALSE)
  }
  pin <- sub("^sha256:", "", tolower(trimws(fingerprint)))
  if (!grepl("^[0-9a-f]{12,64}$", pin)) {
    stop("dataset ", name, ": fingerprint '", fingerprint, "' is not the first twelve or ",
         "more characters of a SHA-256 digest; ", what, " is ", proposal, call. = FALSE)
  }
  if (!any(startsWith(accepted, pin))) {
    stop("dataset ", name, ": ", what, " is not the data pinned as extracted on ", extracted,
         " (fingerprint ", pin, "); its digest begins ", substr(whole, 1, 16), ". If the ",
         "data were extracted again, give the date of the new extraction and pin it: ",
         "extracted = \"YYYY-MM-DD\", ", proposal, call. = FALSE)
  }
  pin
}

# A date the author states, as Python's `stated_date`.
mg_stated_date <- function(name, what, text, optional = FALSE) {
  missing_ <- is.null(text) || (length(text) == 1 && is.na(text))
  if (missing_ && optional) return(NULL)
  if (is.null(text)) {
    stop("dataset ", name, ": give the date the data were extracted or downloaded, as ISO ",
         "8601: ", what, " = \"2024-03-01\", or \"2024-03\" or \"2024\" where that is all ",
         "that is known", call. = FALSE)
  }
  dated <- mg_iso_date(text)
  if (is.null(dated)) {
    stop("dataset ", name, ": ", what, " ", format(text), " is not a date written as ISO ",
         "8601: \"2024-03-01\", \"2024-03\" or \"2024\"", call. = FALSE)
  }
  dated
}

# The data's own dates, each as its first and last day and its ISO text, NA where missing, as
# Python's `as_dated`: a Date or a date-time is a day, text is ISO with a time after the day
# left out, a whole number is a year. Read once for each distinct entry.
mg_spans <- function(name, dates) {
  if (inherits(dates, "Date") || inherits(dates, "POSIXt")) {
    day <- if (inherits(dates, "Date")) dates else as.Date(format(dates, "%Y-%m-%d"))
    return(list(first = day, last = day, iso = format(day, "%Y-%m-%d")))
  }
  if (is.factor(dates)) dates <- as.character(dates)
  if (is.list(dates)) dates <- unlist(dates)
  distinct <- unique(dates)
  first <- rep(as.Date(NA), length(distinct))
  last <- first
  iso <- rep(NA_character_, length(distinct))
  for (i in seq_along(distinct)) {
    item <- distinct[i]
    if (is.na(item) || (is.character(item) && !nzchar(trimws(item)))) next
    dated <- NULL
    if (is.character(item)) {
      dated <- mg_iso_date(strsplit(trimws(item), "[T ]")[[1]][1])
    } else if (is.numeric(item) && item == round(item) && item >= 1000 && item <= 9999) {
      dated <- mg_dated(as.integer(item), NA_integer_, NA_integer_)
    }
    if (is.null(dated)) {
      stop("dataset ", name, ": dates[", match(item, dates), "]: ", format(item),
           " is not a date", call. = FALSE)
    }
    first[i] <- mg_date_first(dated)
    last[i] <- mg_date_last(dated)
    iso[i] <- mg_date_iso(dated)
  }
  at <- match(dates, distinct)
  list(first = first[at], last = last[at], iso = iso[at])
}

# The data's own dates against what the call states, as Python's `_observed`.
mg_observed_dates <- function(name, dates, from, to, when) {
  spans <- mg_spans(name, dates)
  present <- !is.na(spans$first)
  count <- sum(present)
  if (count == 0) stop("dataset ", name, ": dates holds no date", call. = FALSE)
  named <- function(at) {
    shown <- paste0(spans$iso[at[seq_len(min(3, length(at)))]], " at dates[",
                    at[seq_len(min(3, length(at)))], "]", collapse = ", ")
    if (length(at) > 3) paste0(shown, " and ", length(at) - 3, " more") else shown
  }
  outside <- rep(FALSE, length(present))
  if (!is.null(from)) outside <- outside | (present & spans$last < mg_date_first(from))
  if (!is.null(to)) outside <- outside | (present & spans$first > mg_date_last(to))
  if (any(outside)) {
    period <- paste0(if (is.null(from)) "..." else mg_date_iso(from), " to ",
                     if (is.null(to)) "..." else mg_date_iso(to))
    stop("dataset ", name, ": ", sum(outside), " of ", count, " dates lie outside the period ",
         "the data are declared to cover (", period, "): ", named(which(outside)),
         call. = FALSE)
  }
  after <- present & spans$first > mg_date_last(when)
  if (any(after)) {
    stop("dataset ", name, ": ", sum(after), " of ", count, " dates are after the extraction ",
         "on ", mg_date_iso(when), ": ", named(which(after)), call. = FALSE)
  }
  earliest <- which(present)[which.min(spans$first[present])]
  latest <- which(present)[which.max(spans$last[present])]
  list(earliest = spans$iso[earliest], latest = spans$iso[latest], count = count)
}

# What a `dataset()` call states, checked, as Python's `declare`.
mg_declare <- function(name, extracted, covers, version, dates) {
  when <- mg_stated_date(name, "extracted", extracted)
  # A day of grace, as in Python: an extraction made today in a timezone ahead of the
  # machine's is dated tomorrow here.
  if (mg_date_first(when) > Sys.Date() + 1) {
    stop("dataset ", name, ": extracted ", mg_date_iso(when), " is more than a day after today",
         call. = FALSE)
  }
  from <- NULL
  to <- NULL
  if (!is.null(covers)) {
    if (length(covers) != 2) {
      stop("dataset ", name, ": covers is a pair, c(from, to), each an ISO date or NA where ",
           "it is not stated: covers = c(\"1968\", \"2023-12-31\")", call. = FALSE)
    }
    from <- mg_stated_date(name, "covers from", covers[[1]], optional = TRUE)
    to <- mg_stated_date(name, "covers to", covers[[2]], optional = TRUE)
    if (is.null(from) && is.null(to)) {
      stop("dataset ", name, ": covers states neither end; leave it out", call. = FALSE)
    }
    if (!is.null(from) && !is.null(to) && mg_date_first(from) > mg_date_last(to)) {
      stop("dataset ", name, ": covers runs backwards, from ", mg_date_iso(from), " to ",
           mg_date_iso(to), call. = FALSE)
    }
  }
  for (end_of in c("from", "to")) {
    dated <- if (end_of == "from") from else to
    if (!is.null(dated) && mg_date_first(dated) > mg_date_last(when)) {
      stop("dataset ", name, ": the data cannot cover a period after they were extracted, ",
           "and covers ", end_of, " ", mg_date_iso(dated), " is after ", mg_date_iso(when),
           call. = FALSE)
    }
  }
  if (!is.null(version)) {
    if (!is.character(version) || length(version) != 1 || is.na(version)) {
      # A number has no digits of its own: 5.0 is "5" here and "5.0" in Python.
      stop("dataset ", name, ": give the version as text, as the source writes it ",
           "(\"2024 Q1\", \"5.0\")", call. = FALSE)
    }
    version <- trimws(gsub("[[:space:]]+", " ", version))
    if (!nzchar(version)) {
      stop("dataset ", name, ": the version is empty; leave it out where the source has none",
           call. = FALSE)
    }
  }
  observed <- if (is.null(dates)) NULL else mg_observed_dates(name, dates, from, to, when)
  list(extracted = when, from = from, to = to, version = version, observed = observed)
}

# Whether a fragment holds counts of what the data hold and no other result, as
# `counts_only` in Python: each value it emits is under `feasibility.` or `quality.`, and it
# holds no table and no model. Its write does not freeze the plan (#808).
mg_counts_only <- function(document) {
  keys <- as.character(names(document$values))
  all(startsWith(keys, "feasibility.") | startsWith(keys, "quality.")) &&
    length(document$tables) == 0 && length(document$models) == 0
}

# Whether a folder holds a results file the emitters would have kept the plan on writing, as
# `results_written` in Python: one that is more than counts of what the data hold, or one
# that does not read. Its values must be a mapping, as Python's `counts_only` asks, or none.
# Asked before a write, so that a plan kept when results were already there says it came
# late (Basile, 2026-12-14).
mg_results_written <- function(folder) {
  if (!dir.exists(folder)) return(FALSE)
  for (path in sort(list.files(folder, pattern = "\\.json$", full.names = TRUE))) {
    document <- tryCatch(jsonlite::fromJSON(path, simplifyVector = FALSE),
                         error = function(e) NULL)
    if (!is.list(document) || (length(document) > 0 && is.null(names(document)))) {
      return(TRUE)
    }
    values <- document[["values"]]
    mapping <- is.list(values) && (length(values) == 0 || !is.null(names(values)))
    if (!mapping || !mg_counts_only(document)) return(TRUE)
  }
  FALSE
}

# Keep the plan as it stands the first time the analysis writes results, and never again,
# mirroring the Python emitter's `freeze_plan`: design/plan.frozen.yaml holds the plan's
# text, its digest, the day and the script, written as JSON, which is YAML too. `synthetic`
# says every input of that first write was declared synthetic, and `late` that results were
# already in the folder before it, as in Python.
mg_freeze_plan <- function(project_root, script, synthetic = FALSE, late = FALSE) {
  plan <- file.path(project_root, "design", "plan.md")
  frozen <- file.path(project_root, "design", "plan.frozen.yaml")
  if (!file.exists(plan) || file.exists(frozen)) return(invisible(NULL))
  stamp <- format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z", tz = "UTC")
  stamp <- sub("([+-]\\d{2})(\\d{2})$", "\\1:\\2", stamp)
  # A plan that is not UTF-8 text, or holds a NUL as a UTF-16 one does, is not kept, as in
  # Python: rawToChar() stops on a NUL, after the results were written (round 1 of #271).
  bytes <- readBin(plan, "raw", file.info(plan)$size)
  if (any(bytes == as.raw(0))) return(invisible(NULL))
  # Without a byte-order mark, as in Python and as G12 reads the plan (round 1 of #271).
  if (length(bytes) >= 3 && identical(bytes[1:3], as.raw(c(0xef, 0xbb, 0xbf)))) {
    bytes <- bytes[-(1:3)]
  }
  text <- rawToChar(bytes)
  Encoding(text) <- "UTF-8"
  if (!validUTF8(text)) return(invisible(NULL))
  record <- list(
    schema = "manuscript-guard/plan-frozen/1",
    frozen_at = stamp,
    by = script,
    sha256 = mg_source_digest(plan),
    plan = text
  )
  if (isTRUE(synthetic)) record$synthetic <- TRUE
  if (isTRUE(late)) record$late <- TRUE
  json <- jsonlite::toJSON(record, auto_unbox = TRUE, pretty = 2)
  mg_write_lf(as.character(json), frozen)
  invisible(frozen)
}

# The plan's text as the emitters keep it: without a byte-order mark, and NULL where it is
# not UTF-8 text or holds a NUL, as in `mg_freeze_plan`.
mg_plan_text <- function(plan) {
  if (!file.exists(plan)) return(NULL)
  bytes <- readBin(plan, "raw", file.info(plan)$size)
  if (any(bytes == as.raw(0))) return(NULL)
  if (length(bytes) >= 3 && identical(bytes[1:3], as.raw(c(0xef, 0xbb, 0xbf)))) {
    bytes <- bytes[-(1:3)]
  }
  text <- rawToChar(bytes)
  Encoding(text) <- "UTF-8"
  if (!validUTF8(text)) return(NULL)
  text
}

# Whether a record of first reads reads as one `mg_record_first_reads` writes.
mg_first_reads_shaped <- function(record) {
  if (!is.list(record) || !identical(record$schema, "manuscript-guard/first-reads/1")) {
    return(FALSE)
  }
  plans <- record$plans
  reads <- record$reads
  if (!is.list(plans) || (length(plans) > 0 && is.null(names(plans)))) return(FALSE)
  if (!all(vapply(plans, function(t) is.character(t) && length(t) == 1, logical(1)))) {
    return(FALSE)
  }
  if (!is.list(reads)) return(FALSE)
  all(vapply(reads, function(read) {
    is.list(read) && is.character(read$script) && length(read$script) == 1 &&
      is.character(read$input) && length(read$input) == 1 &&
      is.character(read$plan) && length(read$plan) == 1 && read$plan %in% names(plans) &&
      # Each input a path and a digest, as in Python (round 1 of PR 2b).
      is.list(read$inputs) && all(vapply(read$inputs, function(one) {
        is.list(one) && is.character(one$path) && length(one$path) == 1 &&
          is.character(one$sha256) && length(one$sha256) == 1
      }, logical(1)))
  }, logical(1)))
}

# The record of each script's first read of each input, design/first_reads.yaml, mirroring
# the Python emitter's `record_first_reads`: kept once the plan has a line opening with
# `held_out`, bare or quoted, and a colon; each input the record does not yet list for this
# script is added with the time, the digest of every input of the run and the digest of the
# plan, whose text is kept once under that digest; an input declared synthetic is not
# entered; an entry is never changed, and a record that does not read is left as it is.
mg_record_first_reads <- function(project_root, script, input_records) {
  plan <- file.path(project_root, "design", "plan.md")
  path <- file.path(project_root, "design", "first_reads.yaml")
  text <- mg_plan_text(plan)
  if (is.null(text)) return(invisible(NULL))
  if (!grepl("(?m)^[ \\t]*[\"']?held_out[\"']?[ \\t]*:", text, perl = TRUE)) {
    return(invisible(NULL))
  }
  record <- list(schema = "manuscript-guard/first-reads/1", plans = list(), reads = list())
  if (file.exists(path)) {
    read <- tryCatch(
      jsonlite::fromJSON(path, simplifyVector = FALSE),
      error = function(e) NULL
    )
    if (is.null(read) || !mg_first_reads_shaped(read)) return(invisible(NULL))
    record <- read
    if (length(record$plans) == 0) record$plans <- structure(list(), names = character())
  }
  listed <- vapply(record$reads, function(r) paste(r$script, r$input, sep = "\n"),
                   character(1))
  new <- Filter(function(entry) {
    !isTRUE(entry$synthetic) && !(paste(script, entry$path, sep = "\n") %in% listed)
  }, input_records)
  if (length(new) == 0) return(invisible(NULL))
  digest <- mg_source_digest(plan)
  if (is.null(record$plans[[digest]])) record$plans[[digest]] <- text
  stamp <- format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z", tz = "UTC")
  stamp <- sub("([+-]\\d{2})(\\d{2})$", "\\1:\\2", stamp)
  digests <- lapply(input_records, function(entry) list(path = entry$path, sha256 = entry$sha256))
  for (entry in new) {
    record$reads[[length(record$reads) + 1L]] <- list(
      script = script, input = entry$path, read_at = stamp, plan = digest, inputs = digests
    )
  }
  dir.create(dirname(path), showWarnings = FALSE, recursive = TRUE)
  json <- jsonlite::toJSON(record, auto_unbox = TRUE, pretty = 2, null = "null")
  mg_write_lf(as.character(json), path)
  invisible(path)
}

#' Create a results emitter
#'
#' The only supported way for an R analysis to publish a number.
#'
#' @param script Path to the analysis script. Inside a script, pass its own path.
#' @param inputs Character vector of data files read, project-relative or absolute.
#' @param root Project root. Detected from `script` when omitted.
#' @return A list of functions: `value()`, `interval()`, `cell()`, `table()`, `code_list()`,
#'   `add_input()`, `write()`.
#' @examples
#' \dontrun{
#' em <- mg_emitter("analysis/01_model.R", inputs = "data/reports.csv")
#' em$value("cohort.n_reports", 4000L)
#' em$interval("ror", 3.8439, 2.1032, 7.0210, digits = 2)
#' em$write()
#' }
#' @export
# The SHA-256 of the text of each entry of the ledger, by its key, as `entry_digests` in
# Python (`ledger_entries.py`), which says how an entry's text is read: an item of the block
# list under the top-level `entries:`, up to the next item at its indentation or the end of
# the list, the blank and comment lines after it left out, its key the `key:` of its own
# mapping. `lines` are the file's lines as `readLines` gives them, which takes LF, CRLF and
# CR alike. Digested as bytes, so that one that is no UTF-8 is digested as Python does.
mg_ledger_entries <- function(lines) {
  lines <- sub("[ \t]+$", "", lines, perl = TRUE)
  aside <- function(line) !nzchar(line) || grepl("^[ \t]*#", line, perl = TRUE)
  lead <- function(line) attr(regexpr("^[ \t]*", line, perl = TRUE), "match.length")
  item_at <- function(line) {
    found <- regexpr("^[ \t]*-(?:[ \t]+|$)", line, perl = TRUE)
    if (found < 0) return(NULL)
    list(indent = lead(line), end = attr(found, "match.length"))
  }
  key_in <- function(text) {
    found <- regmatches(text, regexec(paste0(
      "^key:[ \t]*([\"']?)([a-z][a-z0-9_]*(?:\\.[a-z0-9_]+)*)\\1[ \t]*(?:#.*)?$"
    ), text, perl = TRUE))[[1]]
    if (length(found) == 0) NULL else found[[3]]
  }
  start <- which(grepl("^entries:[ \t]*(?:#.*)?$", lines, perl = TRUE))
  if (length(start) == 0) return(list())
  items <- list()
  indent <- NULL
  opened <- NULL
  finish <- length(lines) + 1L
  at <- start[[1]] + 1L
  while (at <= length(lines)) {
    line <- lines[[at]]
    if (!aside(line)) {
      item <- item_at(line)
      if (is.null(indent)) {
        if (is.null(item)) return(list())
        indent <- item$indent
      }
      if (!is.null(item) && item$indent == indent) {
        if (!is.null(opened)) items[[length(items) + 1L]] <- c(opened, at)
        opened <- at
      } else if (lead(line) <= indent) {
        finish <- at
        break
      }
    }
    at <- at + 1L
  }
  if (!is.null(opened)) items[[length(items) + 1L]] <- c(opened, finish)
  digests <- list()
  for (span in items) {
    block <- lines[span[[1]]:(span[[2]] - 1L)]
    while (length(block) > 0 && aside(block[[length(block)]])) block <- block[-length(block)]
    first <- item_at(block[[1]])
    content <- substring(block[[1]], first$end + 1L)
    key <- NULL
    column <- NULL
    if (nzchar(content)) {
      column <- first$end
      key <- key_in(content)
    } else {
      rest <- Filter(function(line) !aside(line), block[-1])
      if (length(rest) > 0) column <- lead(rest[[1]])
    }
    if (is.null(key) && !is.null(column)) {
      for (line in block[-1]) {
        if (lead(line) == column) key <- key_in(substring(line, column + 1L))
        if (!is.null(key)) break
      }
    }
    if (is.null(key) || !is.null(digests[[key]])) next
    written <- paste0(paste(block, collapse = "\n"), "\n")
    digests[[key]] <- digest::digest(charToRaw(written), algo = "sha256", serialize = FALSE)
  }
  digests
}

# Where the ledger is, as `_ledger_file` in Python: in the folder `paths.literature` of
# paper.yaml names, or in literature/.
mg_ledger_file <- function(project_root) {
  folder <- "literature"
  paper <- file.path(project_root, "paper.yaml")
  if (file.exists(paper)) {
    read <- tryCatch(yaml::read_yaml(paper, fileEncoding = "UTF-8"), error = function(e) NULL)
    named <- if (is.list(read) && is.list(read$paths)) read$paths$literature else NULL
    if (is.character(named) && length(named) == 1L && !is.na(named) && nzchar(trimws(named))) {
      folder <- named
    }
  }
  file.path(project_root, folder, "ledger.yaml")
}

mg_emitter <- function(script, inputs = character(), root = NULL, ci_level = NULL) {
  script_path <- normalizePath(script, winslash = "/", mustWork = TRUE)
  # The level of every interval emitted without one of its own, as `ci_level` in Python:
  # recorded on its bounds, so that G2 can hold the text's label to it (item 33).
  if (!is.null(ci_level) && !grepl("^[0-9]{1,2}(\\.[0-9]+)?%$", ci_level)) {
    stop("ci_level '", ci_level, "': a level is a percentage, \"95%\" or \"90%\"",
         call. = FALSE)
  }
  project_root <- if (is.null(root)) mg_find_root(dirname(script_path)) else normalizePath(root, winslash = "/")
  # Where a data file is read, from the project root where it is relative (`mg_input_full`),
  # and the path it is recorded under, which says whether two spellings are one file
  # (`mg_input_path`). A file declared is refused where the folder the analysis runs in
  # holds another of that name (`mg_input_clash`), as in Python.
  input_full <- function(path) mg_input_full(path, project_root)
  input_path <- function(path) mg_input_path(input_full(path), project_root)
  input_declared <- function(path) {
    said <- mg_input_clash(path, project_root)
    if (!is.null(said)) stop(said, call. = FALSE)
    input_full(path)
  }
  state <- new.env(parent = emptyenv())
  state$values <- list()
  state$inputs <- as.character(inputs)
  # Where each input is read, resolved when it is declared, so that a `setwd()` before
  # `write()` digests the file declared (F07 of the Known-gaps triage).
  state$full <- vapply(state$inputs, input_declared, character(1), USE.NAMES = FALSE)
  # The path each input is recorded under, beside it, so that `add_input` lists a file once
  # without working out the path of every input before it.
  state$recorded <- vapply(state$full, mg_input_path, character(1), root = project_root,
                           USE.NAMES = FALSE)
  state$restricted <- character()
  state$synthetic <- character()
  # The controls the run emitted, each with the files of its own it read, and the control
  # each such file belongs to, named by the path it is recorded under, as in Python.
  state$controls <- list()
  state$control_inputs <- character()
  # The files of the vault read under a run on the real data, by label, each with where it
  # was read, and the run's id that `vault run` gives; as `_vault` in Python.
  state$vault <- character()
  state$vault_run <- NULL
  # The entries of the ledger the analysis read (`literature`), each with the digest of its
  # own text, and where the ledger is read; as `_ledger` in Python.
  state$ledger <- list()
  state$ledger_at <- NULL
  state$tables <- list()
  state$code_lists <- list()
  state$variables <- list()
  state$models <- list()
  state$steps <- list()
  state$relations <- list()
  state$flows <- list()
  state$corrections <- list()
  state$datasets <- list()
  # Which cells this emitter produced from numbers, per table, in the shape the fragment
  # publishes. G2 reads it and applies the same rule to a fragment from either language;
  # without it, a composed cell and a typed one are the same characters on disk.
  state$composed <- list()

  relative <- function(path) {
    full <- normalizePath(path, winslash = "/", mustWork = TRUE)
    prefix <- paste0(project_root, "/")
    if (startsWith(full, prefix)) substring(full, nchar(prefix) + 1L) else full
  }

  # `of`, `over` and `family` say what a statistic that means nothing alone belongs to,
  # mirroring the Python `value()`: a p value names its estimate with `of` and its family of
  # tests with `family`; a share names its numerator with `of` and its denominator with
  # `over`. G2 warns on a sentence that quotes it without them. `same_as` names another key
  # this one is the same quantity as, as in Python: a second display of one value (APA's
  # ".47" beside "0.47") declared so, which G8 holds to the first. `variable` names the
  # variable of the data dictionary a mean is of, and G15 holds it and each SD of it to the
  # variable's floor, its `range.min`; `skewed_ok` is the sentence giving the reason a mean
  # (SD) of skewed data is reported all the same, as in Python. `dates = "event"` says a date
  # is one of an event in the world, the day a law took effect, and not of the data: G2 does
  # not warn of it as a date of the data emitted as a string (Drug_Japan D38). `at` names the
  # place in an input the value was read at, as in Python: `at = list(path = "data/x.csv",
  # row = 468)`, a list of such places for a value computed from several, `computed = TRUE`
  # for one computed from its one place (`mg_places`); each path one of the script's inputs,
  # or the ledger `literature()` reads, which `write()` holds it to (Drug_Japan D30).
  value <- function(key, value, display = NULL, digits = NULL, unit = NULL,
                    quoted = TRUE, note = NULL, bounds = NULL, bound = NULL,
                    level = NULL, of = NULL, over = NULL, family = NULL,
                    spread = NULL, same_as = NULL, variable = NULL, skewed_ok = NULL,
                    dates = NULL, at = NULL) {
    if (!is.null(state$values[[key]])) {
      stop(key, " emitted twice by ", script_path, call. = FALSE)
    }
    if (is.null(bounds) && !is.null(level)) {
      stop(key, " declares a level without being a bound of anything", call. = FALSE)
    }
    if (identical(same_as, key)) {
      stop(key, " declares same_as itself", call. = FALSE)
    }
    if (identical(of, key) || identical(over, key)) {
      stop(key, " declares itself as what it belongs to", call. = FALSE)
    }
    if (!is.null(over) && is.null(of)) {
      stop(key, ": a share names its numerator with `of` beside its denominator `over`",
           call. = FALSE)
    }
    if (!is.null(family) && (is.null(of) || !is.null(over))) {
      stop(key, ": a family is of p values, each naming its estimate with `of` and no `over`",
           call. = FALSE)
    }
    shown <- mg_display(key, value, display, digits)
    entry <- list(value = value, display = shown)
    if (!is.null(digits)) entry$digits <- as.integer(digits)
    if (!is.null(unit)) entry$unit <- unit
    if (!isTRUE(quoted)) entry$quoted <- FALSE
    if (!is.null(note)) entry$note <- note
    if (!is.null(bounds)) entry$bounds <- bounds
    if (!is.null(bound)) entry$bound <- match.arg(bound, c("low", "high"))
    if (!is.null(level)) entry$level <- level
    if (!is.null(of)) entry$of <- of
    if (!is.null(over)) entry$over <- over
    if (!is.null(family)) entry$family <- family
    if (!is.null(same_as)) entry$same_as <- same_as
    if (!is.null(spread)) {
      if (!(spread %in% c("sd", "se"))) {
        stop(key, ": spread is one of sd, se, not ", spread, call. = FALSE)
      }
      if (!is.null(over) || !is.null(family)) {
        stop(key, ": a spread names the estimate it is of with `of` alone", call. = FALSE)
      }
      entry$spread <- spread
    }
    if (!is.null(variable)) {
      if (!is.character(variable) || length(variable) != 1L || is.na(variable) ||
          !nzchar(trimws(variable))) {
        stop(key, ": variable names an entry of the data dictionary", call. = FALSE)
      }
      entry$variable <- variable
    }
    if (!is.null(skewed_ok)) {
      if (!is.character(skewed_ok) || length(skewed_ok) != 1L || is.na(skewed_ok) ||
          !nzchar(trimws(skewed_ok))) {
        stop(key, ": skewed_ok is a sentence giving the reason", call. = FALSE)
      }
      if (is.null(variable)) {
        stop(key, ": skewed_ok is said of a mean that names its variable with `variable`",
             call. = FALSE)
      }
      entry$skewed_ok <- skewed_ok
    }
    if (!is.null(dates)) {
      if (!identical(dates, "event")) {
        stop(key, ": dates is 'event', the date of an event in the world, not ",
             paste(format(dates), collapse = " "), call. = FALSE)
      }
      entry$dates <- dates
    }
    if (!is.null(at)) entry$at <- mg_places(key, at)
    state$values[[key]] <- entry
    invisible(NULL)
  }

  # The values as the fragment writes them, each place's path the one its input is recorded
  # under, as `_placed_values` in Python: checked when the fragment is written, since a script
  # may declare an input after the value read from it.
  placed_values <- function() {
    read <- state$recorded
    if (!is.null(state$ledger_at)) read <- c(read, input_path(state$ledger_at))
    values <- state$values
    for (key in names(values)) {
      if (is.null(values[[key]]$at)) next
      values[[key]]$at <- lapply(values[[key]]$at, function(place) {
        recorded <- input_path(place$path)
        if (!(recorded %in% read)) {
          stop("'", key, "': its place ", place$path, " is no input of ", script_path,
               ": declare the file with add_input() or dataset(), or read the ledger's entry ",
               "with literature(), before write()", call. = FALSE)
        }
        place$path <- recorded
        place
      })
    }
    values
  }

  # Declare how a family of p values is corrected for multiple comparisons, mirroring the
  # Python `correction()`. "none" is a declaration too, and needs its reason.
  correction <- function(family, method, reason = NULL) {
    if (!nzchar(family) || !nzchar(method)) {
      stop("correction: a family and a method, both named", call. = FALSE)
    }
    if (!is.null(state$corrections[[family]])) {
      stop("correction for ", family, " declared twice by ", script_path, call. = FALSE)
    }
    if (tolower(trimws(method)) == "none" && (is.null(reason) || !nzchar(reason))) {
      stop("correction for ", family, ": 'none' is a decision, and needs its reason",
           call. = FALSE)
    }
    entry <- list(method = method)
    # An empty reason is left out, as Python leaves it, since the schema refuses one (round
    # 1 of #267).
    if (!is.null(reason) && nzchar(reason)) entry$reason <- reason
    state$corrections[[family]] <- entry
    invisible(NULL)
  }

  # Record a choice the analysis made, and hand it back for the analysis to use, mirroring
  # the Python `parameter()`:
  #
  #   alpha <- em$parameter("alpha", 0.05)
  #   z <- qnorm(1 - alpha / 2)
  #
  # Writes `param.alpha`, which the Methods quote as {{results.param.alpha}}. The script is
  # read where the call stands, and the fragment records whether the value handed back is
  # read again: declared is not used, and G2 fails a parameter never read.
  parameter <- function(key, value, display = NULL, digits = NULL, unit = NULL,
                        note = NULL) {
    if (!grepl("^[a-z0-9_]+(\\.[a-z0-9_]+)*$", key)) {
      stop("parameter ", key, ": a key is lowercase letters, digits and underscores, in ",
           "parts joined by dots, so that the Methods can bind it", call. = FALSE)
    }
    full <- paste0("param.", key)
    # Written as typed, as the Python emitter writes it: a threshold is not rounded.
    if (is.double(value) && is.null(display) && is.null(digits)) {
      display <- trimws(formatC(value, digits = 15, format = "g"))
    }
    value(full, value, display = display, digits = digits, unit = unit, note = note)
    state$values[[full]]$role <- "parameter"
    read <- mg_parameter_read(script_path, key)
    if (!is.null(read)) state$values[[full]]$read <- read
    invisible(value)
  }

  # Mark the code a Methods claim describes, run it, and record that it ran, mirroring the
  # Python `step()`:
  #
  #   em$step("ci", {
  #     se <- sqrt(1 / a + 1 / b + 1 / c + 1 / d)
  #     low <- exp(log(ror) - z * se)
  #   })
  #
  # The code runs where the call stands, as if the braces were not there. The Methods point
  # at it with {{method.ci}}. The fragment records its lines and a digest of its code, read
  # as code, with the functions it calls that the analysis defined itself.
  step <- function(name, code) {
    if (!grepl("^[a-z][a-z0-9_]*(\\.[a-z0-9_]+)*$", name)) {
      stop("step ", name, ": a name is lowercase letters, digits and underscores, starting ",
           "with a letter, in parts joined by dots, so that the Methods can bind it",
           call. = FALSE)
    }
    expr <- substitute(code)
    env <- parent.frame()
    read <- mg_step_code(expr, env)
    record <- list()
    lines <- mg_step_lines(script_path, name)
    if (!is.null(lines)) record$lines <- as.integer(lines)
    record$digest <- read$digest
    if (length(read$follows) > 0) record$follows <- I(read$follows)
    if (!is.null(state$steps[[name]]) && !identical(state$steps[[name]], record)) {
      stop("step ", name, " marks two different blocks of code", call. = FALSE)
    }
    state$steps[[name]] <- record
    invisible(eval(expr, env))
  }

  # The version of a piece of software this run used, as the run found it, mirroring the
  # Python `software()`. "R" is the interpreter; any other name must be a package this
  # session has loaded, because the Methods would otherwise name software that computed
  # nothing.
  software <- function(name) {
    if (identical(name, "R")) {
      version <- paste(R.version$major, R.version$minor, sep = ".")
    } else {
      if (!(name %in% loadedNamespaces())) {
        stop("software ", name, ": this session has not loaded it, so it computed none ",
             "of these results", call. = FALSE)
      }
      version <- as.character(utils::packageVersion(name))
    }
    key <- paste0("software.", gsub("[^a-z0-9_]", "_", tolower(name)))
    if (!is.null(state$values[[key]])) {
      stop(key, " emitted twice by ", script_path, call. = FALSE)
    }
    state$values[[key]] <- list(value = version, display = version, label = TRUE,
                                role = "software")
    invisible(version)
  }

  # A coding dictionary the analysis coded with, and its release, mirroring the Python
  # `dictionary()`. A file named is digested as an input; MedDRA's `meddra_release.asc`
  # states its version as the first `$`-separated field of its first line, and is read.
  dictionary <- function(name, release = NULL, release_file = NULL) {
    if (!grepl("[A-Za-z]", name)) {
      stop("dictionary ", name, ": a dictionary is named by its name", call. = FALSE)
    }
    if (!is.null(release) && !is.character(release)) {
      # A number has no digits of its own: 27.0 is "27" here and "27.0" in Python.
      stop("dictionary ", name, ": give the release as text, as the dictionary writes it ",
           "(\"27.0\", not 27.0)", call. = FALSE)
    }
    if (!is.null(release) && (length(release) != 1 || is.na(release))) {
      # One release, as Python's one string: c("B3", "C3") or NA passed as text (round 2 of
      # #287).
      stop("dictionary ", name, ": give one release, as text", call. = FALSE)
    }
    read <- NULL
    if (!is.null(release_file)) {
      full <- input_declared(release_file)
      if (!file.exists(full) || dir.exists(full)) {
        stop("dictionary ", name, ": no file ", release_file, call. = FALSE)
      }
      if (identical(tolower(basename(full)), "meddra_release.asc")) {
        read <- mg_meddra_release(full)
      }
      add_input(release_file)
    }
    given <- NULL
    if (!is.null(release)) {
      given <- trimws(gsub("[[:space:]]+", " ", as.character(release)))
    }
    if (!is.null(given) && !is.null(read) && !identical(given, read)) {
      stop("dictionary ", name, ": release ", given, " was given, and ", basename(full),
           " says ", read, call. = FALSE)
    }
    version <- if (!is.null(read)) read else given
    if (is.null(version) || !nzchar(version)) {
      stop("dictionary ", name, ": give its release, or the file that states it", call. = FALSE)
    }
    key <- paste0("dictionary.", gsub("[^a-z0-9_]", "_", tolower(name)))
    if (!is.null(state$values[[key]])) {
      stop(key, " emitted twice by ", script_path, call. = FALSE)
    }
    state$values[[key]] <- list(value = version, display = version, label = TRUE,
                                role = "dictionary")
    invisible(version)
  }

  # The data the analysis read, by what identifies them, mirroring the Python `dataset()`:
  # the date they were extracted or downloaded, the period they cover, and the source's
  # version where it has one, each emitted as `dataset.<name>.<part>`. `fingerprint` pins the
  # date to the files, twelve or more characters from the start of their digest; a run on
  # other files is refused, and the refusal gives the digest to pin. `dates` is the data's own
  # dates, none of which may lie wholly outside `covers` or after the extraction.
  dataset <- function(name, path, extracted = NULL, fingerprint = NULL, covers = NULL,
                      version = NULL, dates = NULL, restricted = FALSE, synthetic = FALSE) {
    if (!is.character(name) || length(name) != 1 || !grepl("^[a-z0-9][a-z0-9_-]*$", name)) {
      stop("dataset ", format(name), ": a name is lowercase letters, digits, hyphens and ",
           "underscores, as design/data_sources.yaml names a source", call. = FALSE)
    }
    slug <- gsub("-", "_", name, fixed = TRUE)
    taken <- names(state$datasets)
    clash <- taken[gsub("-", "_", taken, fixed = TRUE) == slug]
    if (length(clash) > 0) {
      stop("dataset ", name, ": ", clash[1], " is already declared by ", script_path,
           ", under the same keys", call. = FALSE)
    }
    if (!is.character(path) || length(path) == 0) {
      stop("dataset ", name, ": name the file or files the data are in", call. = FALSE)
    }
    full <- vapply(path, input_declared, character(1), USE.NAMES = FALSE)
    for (i in seq_along(full)) {
      if (!file.exists(full[i]) || dir.exists(full[i])) {
        stop("dataset ", name, ": no file ", path[i], call. = FALSE)
      }
    }
    rel <- vapply(path, input_path, character(1), USE.NAMES = FALSE)
    # A file named twice, however it is spelt, is one file of the data, as in Python
    # (rounds 1 and 2 of #392).
    once <- !duplicated(rel)
    path <- path[once]
    full <- full[once]
    rel <- rel[once]
    whole <- mg_dataset_digest(rel, vapply(full, mg_input_digest, character(1),
                                           USE.NAMES = FALSE))
    # One file is also known by its bytes as they are, which `sha256sum` prints.
    accepted <- whole
    if (length(full) == 1) accepted <- c(accepted, digest::digest(file = full[1], algo = "sha256"))
    what <- if (length(full) == 1) rel[1] else paste0("the ", length(full), " files")
    stated <- mg_declare(name, extracted, covers, version, dates)
    pin <- mg_pin(name, fingerprint, whole, accepted, what, mg_date_iso(stated$extracted))
    add_input(path, restricted = restricted, synthetic = synthetic)
    english <- mg_english(project_root)
    parts <- list(extracted = stated$extracted, covers_from = stated$from, covers_to = stated$to)
    for (part in names(parts)) {
      dated <- parts[[part]]
      if (is.null(dated)) next
      key <- paste0("dataset.", slug, ".", part)
      if (!is.null(state$values[[key]])) stop(key, " emitted twice by ", script_path, call. = FALSE)
      state$values[[key]] <- list(value = mg_date_iso(dated),
                                  display = mg_date_written(dated, english),
                                  label = TRUE, role = "dataset")
    }
    if (!is.null(stated$version)) {
      key <- paste0("dataset.", slug, ".version")
      if (!is.null(state$values[[key]])) stop(key, " emitted twice by ", script_path, call. = FALSE)
      state$values[[key]] <- list(value = stated$version, display = stated$version,
                                  label = TRUE, role = "dataset")
    }
    record <- list(inputs = as.list(rel), fingerprint = pin,
                   extracted = mg_date_iso(stated$extracted))
    covered <- list()
    if (!is.null(stated$from)) covered$from <- mg_date_iso(stated$from)
    if (!is.null(stated$to)) covered$to <- mg_date_iso(stated$to)
    if (length(covered) > 0) record$covers <- covered
    if (!is.null(stated$version)) record$version <- stated$version
    if (!is.null(stated$observed)) record$observed <- stated$observed
    state$datasets[[name]] <- record
    invisible(NULL)
  }

  # Declare a variable a model uses, with the kind it is meant to be, mirroring the Python
  # `variable()`. The data cannot say whether 1 to 4 is a grade, a code or a count.
  variable <- function(name, kind, label, levels = NULL, reference = NULL, unit = NULL,
                       values = NULL) {
    if (!(kind %in% mg_variable_kinds)) {
      stop("variable ", name, ": kind is one of ", paste(mg_variable_kinds, collapse = ", "),
           call. = FALSE)
    }
    if (!is.null(state$variables[[name]])) {
      stop("variable ", name, " declared twice by ", script_path, call. = FALSE)
    }
    entry <- list(kind = kind, label = label)
    if (!is.null(levels)) entry$levels <- I(as.character(levels))
    if (!is.null(reference)) {
      entry$reference <- as.character(reference)
      if (!is.null(levels) && !(entry$reference %in% entry$levels)) {
        stop("variable ", name, ": reference ", reference, " is not a level", call. = FALSE)
      }
    }
    if (!is.null(unit)) entry$unit <- unit
    if (!is.null(values)) entry$observed <- mg_observed(values, kind)
    state$variables[[name]] <- entry
    invisible(NULL)
  }

  # Check a table the analysis read against the data dictionary and emit each count,
  # mirroring the Python `check_data()`: quality.rows (quality.rows.<dataset> where the
  # dictionary lists datasets), quality.<variable>.<check> and quality.rule.<rule>, none a
  # result the manuscript must quote, a count below the custodian's minimum printed "<5".
  # `computed` holds, for each `computed: true` rule, TRUE for each row that breaks it.
  # Returns, for each count but the rows', TRUE for each row it counted, for the script to
  # leave out the ones it means to: `reports[!flags[["age.out_of_range"]], ]`.
  check_data <- function(data, dataset = NULL, computed = NULL) {
    path <- file.path(project_root, "design", "data_dictionary.yaml")
    spec <- mg_read_dictionary(path)
    checked <- mg_check_table(spec, data, dataset, computed)
    minimum <- mg_minimum_cell_count(project_root)
    rows_key <- if (is.null(dataset)) "quality.rows" else paste0("quality.rows.", dataset)
    for (key in c(rows_key, paste0("quality.", names(checked$found)))) {
      if (!is.null(state$values[[key]])) {
        stop(key, " emitted twice by ", script_path, ": check_data checks a table once",
             call. = FALSE)
      }
    }
    add_input(path)
    rows <- as.integer(checked$rows)
    value(rows_key, rows, display = mg_held_back(rows, minimum), quoted = FALSE)
    for (key in names(checked$found)) {
      count <- as.integer(sum(checked$found[[key]]))
      value(paste0("quality.", key), count, display = mg_held_back(count, minimum),
            quoted = FALSE)
    }
    invisible(checked$found)
  }

  # Write the profile of a file of the vault, for its synthetic copy, mirroring the Python
  # `profile()` (profile.R): profiles/data/<name>.profile.json, every count below the
  # custodian's minimum held back, no centile the smallest or largest. `read_as` says how
  # the file was read: delimiter, decimal, encoding, quoting, newline, dates (a column's
  # name to its format) and header_of, the file whose header line is read for its shape.
  profile <- function(data, name, read_as = NULL, dataset = NULL) {
    path <- file.path(project_root, "design", "data_dictionary.yaml")
    dictionary <- if (file.exists(path)) mg_read_dictionary(path) else NULL
    minimum <- mg_minimum_cell_count(project_root)
    document <- mg_profile(data, name, minimum, dictionary, dataset, read_as)
    mg_profile_write(project_root, document)
  }

  # Record a fitted model as the fit describes it, mirroring the Python `model()`.
  # `unit` names the column of the data whose values the rows belong to, mirroring the
  # Python `model()`: G15 warns where there are more rows than units and the fit is neither
  # cluster-robust nor mixed.
  model <- function(key, fit, name, description = NULL, unit = NULL) {
    if (!grepl("^[a-z][a-z0-9_]*$", key)) {
      stop("model ", key, ": a key is lowercase letters, digits and underscores, so that ",
           "its values and its table can be bound", call. = FALSE)
    }
    if (!is.null(state$models[[key]])) {
      stop("model ", key, " recorded twice by ", script_path, call. = FALSE)
    }
    card <- mg_read_fit(fit, unit)
    card$name <- name
    if (!is.null(description)) card$description <- description
    state$models[[key]] <- card
    invisible(NULL)
  }

  # Publish an estimate and its interval as one thing, mirroring the Python `interval()`.
  #
  # R had only `value()`, so the one sentence a disproportionality paper exists to carry - an
  # estimate with its interval - was the sentence an R analysis could not express. Three keys
  # named point, ci_low and ci_high are three unrelated numbers to every gate unless the
  # fragment records which end each bound is, which is what lets G2 refuse an interval quoted
  # backwards. The results file is a cross-language contract, and a rule enforced on one side
  # only is a rule an author steps around by switching language.
  #
  # A second interval on the same estimate - a 90% CI beside the 95%, a credibility interval
  # beside a frequentist one - is named by its `level`, and reuses the estimate rather than
  # publishing it twice:
  #
  #   em$interval("ror", 3.8439, 2.1032, 7.0210, digits = 2)
  #   em$interval("ror", low = 2.5104, high = 5.8722, level = "90%", digits = 2)
  interval <- function(key, point = NULL, low = NULL, high = NULL, level = NULL,
                       digits = NULL, unit = NULL, quoted = TRUE) {
    if (is.null(low) || is.null(high)) {
      stop(key, ": an interval needs both `low` and `high`", call. = FALSE)
    }
    point_key <- paste0(key, ".point")
    if (is.null(point)) {
      if (is.null(state$values[[point_key]])) {
        stop(
          key, ": no `point` given and ", point_key, " has not been emitted. Publish the ",
          "estimate with its first interval, then add further levels",
          call. = FALSE
        )
      }
      given <- FALSE
      point <- state$values[[point_key]]$value
    } else {
      given <- TRUE
    }
    # Every part is read before any key is written, so that a refusal leaves nothing
    # behind: the estimate was written first, and a script that caught a refused bound and
    # called again was told it emitted the estimate twice (round 1 of #812), as in Python.
    stem <- if (is.null(level)) "ci" else paste0("ci", mg_level_slug(level))
    parts <- list(list(paste0(key, ".", stem, "_low"), low),
                  list(paste0(key, ".", stem, "_high"), high))
    if (given) parts <- c(list(list(point_key, point)), parts)
    for (part in parts) {
      # Before the bracket: a NaN brackets nothing, and the comparison stopped R in its own
      # words, naming no key.
      problem <- mg_missing_problem(part[[2]])
      if (!is.null(problem)) {
        mg_missing_refusal(part[[1]], problem, point = point_key)
      }
      if (!is.null(state$values[[part[[1]]]])) {
        stop(part[[1]], " emitted twice by ", script_path, call. = FALSE)
      }
    }
    if (!(low <= point && point <= high)) {
      stop(
        key, ": the interval does not bracket the estimate - ", format(low), " to ",
        format(high), " around ", format(point), ". Check the order of the arguments",
        call. = FALSE
      )
    }
    for (part in parts) mg_display(part[[1]], part[[2]], NULL, digits)
    if (given) value(point_key, point, digits = digits, unit = unit, quoted = quoted)
    recorded <- if (is.null(level)) ci_level else level
    value(
      paste0(key, ".", stem, "_low"), low, digits = digits, unit = unit, quoted = quoted,
      bounds = point_key, bound = "low", level = recorded
    )
    value(
      paste0(key, ".", stem, "_high"), high, digits = digits, unit = unit, quoted = quoted,
      bounds = point_key, bound = "high", level = recorded
    )
    invisible(NULL)
  }

  # A control, mirroring the Python `control()`: published as `interval()` publishes an
  # estimate, `<key>.point`, `<key>.ci_low` and `<key>.ci_high`, quoted, and named in the
  # fragment's `controls`. `inputs` names the files a simulated control reads: each is an
  # input of the run, declared synthetic and marked as this control's, so that G1 does not
  # take the run's other results to come from synthetic data.
  control <- function(key, estimate, lower, upper, inputs = NULL, digits = NULL) {
    if (!grepl("^[a-z][a-z0-9_]*(\\.[a-z0-9_]+)*$", key)) {
      stop("control '", key, "': a key is lower case, digits and underscores, joined by dots",
           call. = FALSE)
    }
    if (!is.null(state$controls[[key]])) {
      stop("control ", key, ": it is emitted once", call. = FALSE)
    }
    given <- as.character(inputs)
    recorded <- vapply(given, input_path, character(1), USE.NAMES = FALSE)
    # One file named twice, or spelt two ways, is one input, as in Python (round 2 of #599).
    once <- !duplicated(recorded)
    given <- given[once]
    recorded <- recorded[once]
    for (path in recorded) {
      owner <- if (path %in% names(state$control_inputs)) state$control_inputs[[path]] else NULL
      if (!is.null(owner) || path %in% state$recorded) {
        stop("control ", key, ": ", path, " is ",
             if (!is.null(owner)) paste0("control ", owner, "'s data") else "an input of the run",
             "; a control's inputs are its own, read by nothing else in the run",
             call. = FALSE)
      }
    }
    interval(key, estimate, lower, upper, digits = digits)
    for (i in seq_along(given)) {
      state$control_inputs[[recorded[[i]]]] <- key
      add_input(given[[i]], synthetic = TRUE)
    }
    state$controls[[key]] <- list(inputs = I(recorded))
    invisible(NULL)
  }

  # Column headers are recorded with no `row`, matching the fragment schema and the Python
  # emitter's internal keying.
  HEADER <- -2L
  # The caption is recorded as `caption = TRUE` with no row or column, as Python does: the
  # schema keeps `row` and `column` indexes into the table.
  CAPTION <- -1L

  format_cell <- function(key, row, column, cell, digits) {
    where <- if (identical(row, CAPTION)) {
      paste0("caption of table '", key, "'")
    } else if (identical(row, HEADER)) {
      paste0("table '", key, "' column ", column, " header")
    } else {
      paste0("table '", key, "' row ", row, " column ", column)
    }
    record <- function(template, parts) {
      entry <- if (identical(row, CAPTION)) {
        list(caption = TRUE, template = template)
      } else {
        list(column = as.integer(column), template = template)
      }
      if (!identical(row, HEADER) && !identical(row, CAPTION)) entry$row <- as.integer(row)
      if (length(parts) > 0) entry$parts <- as.list(as.character(parts))
      state$composed[[key]] <- c(state$composed[[key]], list(entry))
    }

    if (inherits(cell, "mg_composed")) {
      shown <- vapply(
        seq_along(cell$parts),
        function(i) {
          part <- cell$parts[[i]]
          if (is.list(part)) {
            second <- part[[2]]
            if (is.character(second)) {
              mg_display(where, part[[1]], second, NULL)
            } else {
              mg_display(where, part[[1]], NULL, second)
            }
          } else {
            mg_display(where, part, NULL, NULL)
          }
        },
        character(1)
      )
      text <- paste0(cell$pieces, c(shown, ""), collapse = "")
      # The literal is the template with its placeholders removed: the part the script
      # typed, checked like any other text. Without it, "{} (n = 412)" would smuggle a
      # count into the table under the exemption the composed cell carries.
      record(cell$template, shown)
      return(text)
    }
    if (inherits(cell, "mg_verbatim")) {
      # Recorded as a code-list cell, not as a composed one. Rebuilding it from its own
      # declared part proves nothing - the part would be the text - so the gate checks it
      # against the code list published in the same fragment. Matches the Python emitter.
      entry <- list(column = as.integer(column), template = "", codes = TRUE)
      if (!identical(row, HEADER)) entry$row <- as.integer(row)
      state$composed[[key]] <- c(state$composed[[key]], list(entry))
      return(cell$text)
    }
    # A logical NA printed "FALSE", and a NaN stopped R naming no cell.
    problem <- mg_missing_problem(cell)
    if (!is.null(problem)) {
      mg_missing_refusal(where, problem)
    }
    if (is.logical(cell)) {
      return(if (isTRUE(cell)) "TRUE" else "FALSE")
    }
    if (is.numeric(cell)) {
      wanted <- if (is.list(digits)) digits[[as.character(column)]] else digits
      shown <- mg_display(where, cell, NULL, wanted)
      # Recorded like a composed cell, because that is what it is: a number the emitter
      # formatted. Only the emitter knows that, so without the record a plain numeric cell
      # is indistinguishable from a typed one the moment anyone reads the file.
      record("{}", shown)
      return(shown)
    }
    if (is.character(cell)) {
      if (mg_numeric_text(cell)) {
        stop(
          where, ": '", cell, "' is a number written as text. Pass the number itself so it ",
          "is formatted here and traceable to this analysis; a numeric string is typed by ",
          "hand and compared to nothing",
          call. = FALSE
        )
      }
      return(cell)
    }
    stop(where, ": cells must be numbers or text", call. = FALSE)
  }

  #' Record a table. Cells are formatted here rather than in the manuscript.
  table_ <- function(key, columns, rows, caption = NULL, align = NULL,
                     quoted = TRUE, digits = NULL) {
    if (!is.null(state$tables[[key]])) {
      stop("table '", key, "' emitted twice by ", script_path, call. = FALSE)
    }
    width <- length(columns)
    for (i in seq_along(rows)) {
      if (length(rows[[i]]) != width) {
        stop(
          "table '", key, "': row ", i - 1L, " has ", length(rows[[i]]),
          " cells, header has ", width,
          call. = FALSE
        )
      }
    }

    header <- vapply(
      seq_along(columns),
      function(c) format_cell(key, HEADER, c - 1L, columns[[c]], NULL),
      character(1)
    )
    # The caption takes what a cell takes, for the reason the headers do: stored raw, a count
    # in it could only be typed, and a typed count is refused. Formatted after the headers and
    # before the body so the `composed` entries come out in the order Python writes them.
    shown_caption <- if (is.null(caption)) NULL else format_cell(key, CAPTION, -1L, caption, NULL)
    body <- lapply(seq_along(rows), function(r) {
      as.list(vapply(
        seq_along(rows[[r]]),
        function(c) format_cell(key, r - 1L, c - 1L, rows[[r]][[c]], digits),
        character(1)
      ))
    })

    # A binding in emitted text is never resolved, so it can only print as braces. A study's
    # captions reached the .docx holding `{{pc.design...}}` with check clean. Python refuses
    # this when the fragment is written; R checks no table there, so it refuses it here.
    texts <- c(shown_caption, header, unlist(body))
    places <- c(
      if (!is.null(shown_caption)) paste0("caption of table '", key, "'"),
      paste0("table '", key, "' column ", seq_along(header) - 1L, " header"),
      unlist(lapply(seq_along(body), function(r) {
        paste0("table '", key, "' row ", r - 1L, " column ", seq_along(body[[r]]) - 1L)
      }))
    )
    found <- regmatches(texts, regexpr("\\{\\{[^{}\n]*\\}\\}", texts))
    if (length(found) > 0) {
      at <- which(grepl("\\{\\{[^{}\n]*\\}\\}", texts))[[1]]
      stop(
        places[[at]], ": '", texts[[at]], "' holds the binding ", found[[1]],
        ", and bindings are resolved in the manuscript's prose, never inside emitted content, ",
        "so it would print as typed. Emit the value it stands for and compose the text with ",
        "it, as cell(\"... {} ...\", value), or move the sentence into the prose",
        call. = FALSE
      )
    }

    spec <- list(columns = as.list(header), rows = body)
    if (!is.null(shown_caption)) spec$caption <- shown_caption
    if (!is.null(align)) {
      if (length(align) != width) {
        stop("table '", key, "': align has ", length(align), " entries, need ", width,
             call. = FALSE)
      }
      spec$align <- as.list(as.character(align))
    }
    if (!isTRUE(quoted)) spec$quoted <- FALSE
    state$tables[[key]] <- spec
    invisible(NULL)
  }

  #' The table of codes RECORD 6.1 asks for, built from the lists the analysis used.
  code_list <- function(key, entries, caption = NULL,
                        columns = c("Concept", "Coding system", "Codes")) {
    rows <- vector("list", length(entries))
    structured <- vector("list", length(entries))
    for (i in seq_along(entries)) {
      entry <- entries[[i]]
      missing <- setdiff(c("concept", "system", "codes"), names(entry))
      if (length(missing) > 0) {
        stop("code list '", key, "' entry ", i - 1L, ": missing ",
             paste(sort(missing), collapse = ", "), call. = FALSE)
      }
      codes <- as.character(entry$codes)
      if (length(codes) == 0) {
        stop(
          "code list '", key, "' entry ", i - 1L, ": no codes. An empty list published as a ",
          "definition says the concept matched nothing, which is a finding, not a ",
          "formatting choice",
          call. = FALSE
        )
      }
      # Joined here rather than by the caller, which is what makes the cell emitter output
      # rather than the script's prose - the same bargain as a composed cell.
      rows[[i]] <- list(
        as.character(entry$concept),
        as.character(entry$system),
        mg_verbatim(paste(codes, collapse = ", "))
      )
      structured[[i]] <- list(
        concept = as.character(entry$concept),
        system = as.character(entry$system),
        codes = as.list(codes)
      )
    }
    table_(key, as.character(columns), rows, caption = caption)
    state$code_lists[[key]] <- structured
    invisible(NULL)
  }

  # Declare arithmetic between results, which G8 then holds them to, mirroring the Python
  # `relation()`:
  #
  #   em$relation("sum", "cohort.n", c("cohort.n_men", "cohort.n_women"))
  #   em$relation("ratio", "rate.per_1000", c("events.n", "person_years"), scale = 1000)
  #
  # A sum is the key equal to the sum of the others; a difference the first less the
  # second; a ratio the first over the second, times `scale`; `at_most` the key no more than
  # the other; `in_order` the key not after the other. The keys may be another script's.
  relation <- function(kind, key, of, scale = NULL) {
    arity <- c(sum = 0L, difference = 2L, ratio = 2L, at_most = 1L, in_order = 1L)
    if (!is.character(kind) || length(kind) != 1L || !kind %in% names(arity)) {
      stop("relation '", key, "': the kinds are ", paste(names(arity), collapse = ", "),
           call. = FALSE)
    }
    # as.character drops the names a named vector carries, so a named `of` is still an
    # array of keys; and a key that is none of the results' is refused here, not at
    # `write`, as the Python `relation()` refuses it (round 1 of #293).
    of <- as.character(of)
    keys <- c(as.character(key), of)
    bad <- keys[!grepl("^[a-z][a-z0-9_]*(\\.[a-z0-9_]+)*$", keys)]
    if (!is.character(key) || length(key) != 1L || length(bad) > 0L) {
      stop("relation '", paste(key, collapse = ", "), "': '",
           if (length(bad) > 0L) bad[[1]] else paste(key, collapse = ", "),
           "' is no results key", call. = FALSE)
    }
    expected <- arity[[kind]]
    if (expected > 0L && length(of) != expected) {
      stop("relation '", key, "': a ", kind, " is of ", expected, " key(s), not ", length(of),
           call. = FALSE)
    }
    if (length(of) == 0L) {
      stop("relation '", key, "': a ", kind, " is of at least one key", call. = FALSE)
    }
    if (!is.null(scale) && kind != "ratio") {
      stop("relation '", key, "': only a ratio has a scale", call. = FALSE)
    }
    if (!is.null(scale) && !(is.numeric(scale) && length(scale) == 1L && is.finite(scale) &&
                             scale > 0)) {
      stop("relation '", key, "': a ratio's scale is a positive number", call. = FALSE)
    }
    entry <- list(kind = kind, key = key, of = as.list(of))
    if (!is.null(scale)) entry$scale <- scale
    state$relations[[length(state$relations) + 1L]] <- entry
    invisible(NULL)
  }

  # Record a flow of participants or records, every count a result of its own, mirroring
  # the Python `flow()`. Stages, each step's reasons and the arms are named vectors, the
  # names their labels:
  #
  #   em$flow("consort",
  #           stages = c("Assessed for eligibility" = 412, "Randomised" = 300),
  #           exclusions = list(c("Not meeting criteria" = 87, "Declined" = 25)),
  #           arms = c(Drug = 151, Placebo = 149))
  #
  # Each stage less its exclusions is the next stage, and the arms sum to the last stage.
  # `overlapping` names the steps whose reasons overlap, `3` for the step from stage 3 to
  # stage 4, or is TRUE for every step: their reasons may then sum to more than the step
  # removed, and the stages must still agree.
  flow <- function(key, stages, exclusions, arms = NULL, overlapping = FALSE,
                   quoted = TRUE) {
    if (!is.character(key) || length(key) != 1L || !grepl("^[a-z][a-z0-9_]*$", key)) {
      stop("flow '", key, "': a key is lowercase letters, digits and underscores",
           call. = FALSE)
    }
    if (!is.null(state$flows[[key]])) {
      stop("flow '", key, "' recorded twice by ", script_path, call. = FALSE)
    }
    if (!is.list(exclusions)) exclusions <- list(exclusions)
    if (length(stages) < 2L || length(exclusions) != length(stages) - 1L) {
      stop(sprintf(paste0("flow '%s': %d stage(s) need %d set(s) of exclusions, one for each ",
                          "step, and there are %d"),
                   key, length(stages), max(length(stages) - 1L, 1L), length(exclusions)),
           call. = FALSE)
    }
    groups <- c(list(stages), exclusions, if (length(arms) > 0) list(arms))
    for (counts in groups) {
      if (length(counts) == 0L) next
      if (!is.numeric(counts) || any(!is.finite(counts)) || any(counts != round(counts)) ||
          any(counts < 0)) {
        stop("flow '", key, "': every count is a whole number, none below 0", call. = FALSE)
      }
      labels <- names(counts)
      if (is.null(labels) || any(is.na(labels) | !nzchar(labels))) {
        stop("flow '", key, "': every count is named by its label", call. = FALSE)
      }
    }
    steps <- length(stages) - 1L
    if (is.logical(overlapping) && length(overlapping) == 1L && !is.na(overlapping)) {
      overlapping <- isTRUE(overlapping)
    } else if (is.numeric(overlapping) && length(overlapping) > 0L &&
               all(is.finite(overlapping)) && all(overlapping == round(overlapping)) &&
               all(overlapping >= 1) && all(overlapping <= steps)) {
      overlapping <- as.list(sort(unique(as.integer(unname(overlapping)))))
    } else {
      stop("flow '", key, "': overlapping is TRUE, FALSE, or the numbers of the steps whose ",
           "reasons overlap, from 1 to ", steps, call. = FALSE)
    }
    whole <- function(counts) if (length(counts) == 0L) integer() else as.integer(counts)
    problem <- mg_flow_problem(whole(stages), lapply(exclusions, whole), whole(arms),
                               overlapping)
    if (!is.null(problem)) stop("flow '", key, "': ", problem, call. = FALSE)

    record <- list(stages = list(), exclusions = list(), overlapping = overlapping)
    for (n in seq_along(stages)) {
      name <- sprintf("flow.%s.stage.%d", key, n)
      value(name, as.integer(stages[[n]]), quoted = quoted)
      record$stages[[n]] <- list(label = names(stages)[[n]], key = name)
    }
    for (n in seq_along(exclusions)) {
      step <- exclusions[[n]]
      reasons <- list()
      for (m in seq_along(step)) {
        name <- sprintf("flow.%s.excluded.%d.%d", key, n, m)
        value(name, as.integer(step[[m]]), quoted = quoted)
        reasons[[m]] <- list(reason = names(step)[[m]], key = name)
      }
      record$exclusions[[n]] <- reasons
    }
    if (length(arms) > 0) {
      record$arms <- list()
      for (n in seq_along(arms)) {
        name <- sprintf("flow.%s.arm.%d", key, n)
        value(name, as.integer(arms[[n]]), quoted = quoted)
        record$arms[[n]] <- list(label = names(arms)[[n]], key = name)
      }
    }
    state$flows[[key]] <- record
    invisible(NULL)
  }

  # `restricted` says the data custodian forbids the file leaving their hands: G1 then fails
  # while git tracks it. `synthetic` says it is not the real data, a simulation, a dummy
  # extract or a test fixture: G1 then says so of every result the manuscript quotes from
  # this run, and fails at submission.
  add_input <- function(path, restricted = FALSE, synthetic = FALSE) {
    # One path or several, as `list.files()` gives them. One already declared, however it is
    # spelt, is not listed twice, and its marks go by the path it is recorded under.
    path <- as.character(path)
    full <- vapply(path, input_declared, character(1), USE.NAMES = FALSE)
    recorded <- vapply(full, mg_input_path, character(1), root = project_root,
                       USE.NAMES = FALSE)
    if (!is.null(state$ledger_at) && input_path(state$ledger_at) %in% recorded) {
      stop(mg_ledger_read_by_entry(input_path(state$ledger_at)), call. = FALSE)
    }
    owned <- recorded %in% state$recorded & recorded %in% names(state$control_inputs)
    if (any(owned)) {
      first <- recorded[owned][[1]]
      stop(first, " is control ", state$control_inputs[[first]], "'s data; a control's ",
           "inputs are its own, read by nothing else in the run", call. = FALSE)
    }
    new <- !duplicated(recorded) & !(recorded %in% state$recorded)
    state$inputs <- c(state$inputs, path[new])
    state$full <- c(state$full, full[new])
    state$recorded <- c(state$recorded, recorded[new])
    if (isTRUE(restricted)) state$restricted <- c(state$restricted, recorded)
    if (isTRUE(synthetic)) state$synthetic <- c(state$synthetic, recorded)
    invisible(NULL)
  }

  # The value of the ledger's entry `key`, read for the analysis, which records that it read
  # that entry, as `literature()` in Python:
  #
  #   wada <- em$literature("wada2011.table1_cannabis_lifetime_users_2007")
  #   if (wada != users_2007) stop("the household estimate is not the one Wada printed")
  #
  # G1 holds the results to the entries read alone, so another entry added or changed makes
  # nothing stale (Drug_Japan D29), and G2 counts an entry so read as in use (D36).
  literature <- function(key) {
    if (!requireNamespace("yaml", quietly = TRUE)) {
      stop("literature reads the ledger with the yaml package: install.packages(\"yaml\")",
           call. = FALSE)
    }
    ledger <- mg_ledger_file(project_root)
    recorded <- input_path(ledger)
    if (recorded %in% state$recorded) stop(mg_ledger_read_by_entry(recorded), call. = FALSE)
    if (!file.exists(ledger)) {
      stop("literature('", key, "'): there is no ledger at ", recorded, call. = FALSE)
    }
    document <- yaml::read_yaml(ledger, fileEncoding = "UTF-8")
    found <- Filter(function(entry) is.list(entry) && identical(entry$key, key) &&
                      "value" %in% names(entry), document$entries)
    if (length(found) == 0) {
      stop("literature('", key, "'): ", recorded, " has no entry of that key", call. = FALSE)
    }
    digest <- mg_ledger_entries(readLines(ledger, warn = FALSE, encoding = "UTF-8"))[[key]]
    if (is.null(digest)) {
      stop("literature('", key, "'): the entry is not an item of the block list under ",
           "`entries:` in ", recorded, ", as the tool writes one, so its text cannot be told ",
           "from the rest; write it so, or declare the file whole with add_input() and read ",
           "it yourself", call. = FALSE)
    }
    state$ledger_at <- ledger
    state$ledger[[key]] <- digest
    found[[1]]$value
  }

  provenance <- function() {
    # Each file once, digested where the analysis read it.
    input_records <- lapply(which(!duplicated(state$recorded)), function(i) {
      path <- state$recorded[[i]]
      full <- state$full[[i]]
      if (!file.exists(full)) stop("declared input does not exist: ", full, call. = FALSE)
      record <- list(
        path = path,
        sha256 = mg_input_digest(full),
        # The bytes as they are, which a Git LFS or git-annex pointer names the content by,
        # so G1 can tell an input that is not fetched (item 35). As `raw_sha256` in Python.
        raw_sha256 = digest::digest(file = full, algo = "sha256"),
        bytes = as.integer(file.info(full)$size)
      )
      if (path %in% state$restricted) record$restricted <- TRUE
      if (path %in% state$synthetic) record$synthetic <- TRUE
      # A simulated control's own data: synthetic, and no taint on the rest, as in Python.
      if (path %in% names(state$control_inputs)) record$control <- state$control_inputs[[path]]
      record
    })
    # The ledger read entry by entry: the file as it was, and the digest of each entry
    # read, which G1 compares rather than the file's; as in Python, after the others.
    if (!is.null(state$ledger_at)) {
      full <- state$ledger_at
      if (!file.exists(full)) stop("the ledger read does not exist: ", full, call. = FALSE)
      input_records[[length(input_records) + 1L]] <- list(
        path = input_path(full),
        sha256 = mg_input_digest(full),
        raw_sha256 = digest::digest(file = full, algo = "sha256"),
        bytes = as.integer(file.info(full)$size),
        entries = state$ledger
      )
    }
    # Each file of the vault by its label, never by where the folder is, after the others,
    # as in Python. Every one is restricted.
    vault_records <- lapply(names(state$vault), function(label) {
      full <- state$vault[[label]]
      list(
        path = paste0("vault:", label),
        sha256 = mg_input_digest(full),
        raw_sha256 = digest::digest(file = full, algo = "sha256"),
        bytes = as.integer(file.info(full)$size),
        restricted = TRUE,
        vault = TRUE
      )
    })
    input_records <- c(input_records, vault_records)

    vcs <- mg_vcs(project_root)

    packages <- vapply(
      sessionInfo()$otherPkgs,
      function(p) as.character(p$Version),
      character(1)
    )

    session <- list(
      language = "R",
      version = paste(R.version$major, R.version$minor, sep = "."),
      platform = R.version$platform
    )
    # An empty R list serialises as [], and the schema asks for an object here. Omitting
    # the key is both valid and more honest than writing an empty container.
    if (length(packages) > 0) session$packages <- as.list(packages)

    # The packages the analysis ran with, as the project's lockfiles pin them, mirroring the
    # Python emitter's `environment`, in the same order: by name, as bytes compare. G1 says
    # when one changed after the results were written.
    # Listed, not globbed: a root whose path holds brackets, "Study [2024]", is no pattern.
    # Each under the name the folder lists, matched in any case where the system ignores
    # case, on Windows, as Python's `fnmatch` matches it (F07 of the Known-gaps triage).
    lock_names <- list.files(project_root, all.files = TRUE, no.. = TRUE)
    lock_names <- lock_names[grepl(
      "^(renv\\.lock|uv\\.lock|poetry\\.lock|environment\\.yml|requirements.*\\.txt)$",
      lock_names, ignore.case = .Platform$OS.type == "windows"
    )]
    lock_paths <- file.path(project_root, lock_names)
    lock_paths <- lock_paths[file.exists(lock_paths) & !dir.exists(lock_paths)]
    lock_paths <- lock_paths[order(basename(lock_paths), method = "radix")]
    environment <- lapply(lock_paths, function(path) {
      # Line endings left out, as Python's `lockfile_digest`: see the Python emitter.
      list(path = relative(path), sha256 = mg_lockfile_digest(path))
    })

    # "+0900" is not RFC 3339; the offset needs its colon.
    stamp <- format(Sys.time(), "%Y-%m-%dT%H:%M:%S%z")
    stamp <- sub("([+-]\\d{2})(\\d{2})$", "\\1:\\2", stamp)

    provenance <- list(
      generated_by = relative(script_path),
      # Mirrors the Python emitter. G1 compares this rather than modification times,
      # because an mtime is set by `touch`. Line-ending-normalised, like Python's
      # `source_digest`: git rewrites line endings on checkout, and CRLF instead of LF
      # cannot change what a script computed. Hashing raw bytes made G1 report
      # `script-newer` for a script nobody had touched. The two emitters have to agree
      # here, or an R-written fragment and a Python-written one describe the same file
      # differently.
      generated_by_sha256 = mg_source_digest(script_path),
      generated_at = stamp,
      tool = list(name = "manuscriptguard", version = mg_package_version),
      inputs = input_records,
      environment = environment,
      session = session
    )
    if (length(vcs) > 0) provenance$vcs <- vcs
    # The run on the real data these results came from, and whether a person has released
    # them, as in Python.
    if (length(state$vault) > 0) {
      provenance$vault <- list(run = state$vault_run, released = FALSE)
    }
    provenance
  }

  # The path to read a file of the vault at, declared as read: the real file under a run on
  # the real data, where `vault run` sets MANUSCRIPT_GUARD_VAULT, recorded as `vault:<label>`
  # and restricted; otherwise the synthetic copy in data/synthetic/, declared synthetic, and
  # refused where there is none. As `vault_input` in Python, case for case.
  vault_input <- function(label) {
    label <- mg_vault_label(label)
    folder <- Sys.getenv("MANUSCRIPT_GUARD_VAULT", "")
    if (nzchar(folder)) {
      full <- file.path(folder, label)
      if (!file.exists(full) || dir.exists(full)) {
        stop("vault:", label, " is not in the vault's folder: is it the label ",
             "design/vault.yaml registers?", call. = FALSE)
      }
      state$vault[[label]] <- full
      run <- Sys.getenv("MANUSCRIPT_GUARD_VAULT_RUN", "")
      state$vault_run <- if (nzchar(run)) run else NULL
      return(full)
    }
    full <- file.path(project_root, "data", "synthetic", label)
    if (!file.exists(full) || dir.exists(full)) {
      stop("data/synthetic/", label, " is not there: the analysis runs on a synthetic copy ",
           "outside a vault run. Make one with `manuscript-guard vault synthesize`, from the ",
           "released profile, or put one there yourself", call. = FALSE)
    }
    add_input(full, synthetic = TRUE)
    full
  }

  write <- function(path = NULL) {
    if (is.null(path)) {
      dir.create(file.path(project_root, "results"), showWarnings = FALSE, recursive = TRUE)
      stem <- sub("\\.[Rr]$|\\.[Rr]md$|\\.qmd$", "", basename(script_path))
      path <- file.path(project_root, "results", paste0(stem, ".json"))
    } else if (!grepl("^([A-Za-z]:)?[/\\\\]", path)) {
      path <- file.path(project_root, path)
    }
    dir.create(dirname(path), showWarnings = FALSE, recursive = TRUE)

    document <- list(
      schema = "manuscript-guard/results/1",
      provenance = provenance(),
      # An unnamed empty list would be written `[]`, which the results schema refuses.
      values = if (length(state$values) > 0) placed_values() else structure(list(), names = character())
    )
    if (length(state$tables) > 0) {
      document$tables <- lapply(names(state$tables), function(key) {
        spec <- state$tables[[key]]
        entries <- state$composed[[key]]
        if (length(entries) > 0) spec$composed <- entries
        spec
      })
      names(document$tables) <- names(state$tables)
    }
    if (length(state$code_lists) > 0) document$code_lists <- state$code_lists
    if (length(state$variables) > 0) document$variables <- state$variables
    if (length(state$models) > 0) document$models <- state$models
    if (length(state$steps) > 0) document$steps <- state$steps
    if (length(state$relations) > 0) document$relations <- state$relations
    if (length(state$flows) > 0) document$flows <- state$flows
    if (length(state$corrections) > 0) document$corrections <- state$corrections
    if (length(state$datasets) > 0) document$datasets <- state$datasets
    if (length(state$controls) > 0) document$controls <- state$controls
    # jsonlite writes an infinite number as the string "Inf", and Python writes Infinity,
    # which json reads back as the number: each is marked, then written as Python writes it,
    # so that one call writes one fragment in either language (round 2 of #812).
    marks <- c(Infinity = "mg-infinity-5f3c2a9e", `-Infinity` = "mg-minus-infinity-5f3c2a9e")
    for (key in names(document$values)) {
      shown <- document$values[[key]]$value
      if (is.numeric(shown) && length(shown) == 1 && is.infinite(shown)) {
        document$values[[key]]$value <- marks[[if (shown > 0) "Infinity" else "-Infinity"]]
      }
    }
    json <- jsonlite::toJSON(document, auto_unbox = TRUE, pretty = 2, digits = NA, null = "null")
    json <- as.character(json)
    for (written in names(marks)) {
      json <- gsub(paste0("\"", marks[[written]], "\""), written, json, fixed = TRUE)
    }
    # Asked before the write, which replaces this script's own results of a run before;
    # not at all once the plan is kept, as on every run after the first.
    late <- !mg_counts_only(document) &&
      !file.exists(file.path(project_root, "design", "plan.frozen.yaml")) &&
      mg_results_written(dirname(path))
    mg_write_lf(json, path)

    # The sidecar digest, byte-identical in intent to the Python emitter's: hash the file
    # you just wrote, so a later hand-edit cannot pass unnoticed.
    checksum <- digest::digest(file = path, algo = "sha256")
    mg_write_lf(paste0(checksum, "  ", basename(path)), paste0(path, ".sha256"))
    if (!mg_counts_only(document)) {
      # By the path each is recorded under, which is how `synthetic` names them.
      every <- length(state$recorded) > 0 && all(state$recorded %in% state$synthetic)
      mg_freeze_plan(project_root, relative(script_path), every, late)
    }
    mg_record_first_reads(project_root, relative(script_path), document$provenance$inputs)
    invisible(path)
  }

  list(
    value = value,
    correction = correction,
    parameter = parameter,
    software = software,
    dictionary = dictionary,
    dataset = dataset,
    variable = variable,
    check_data = check_data,
    profile = profile,
    model = model,
    step = step,
    interval = interval,
    control = control,
    cell = mg_cell,
    table = table_,
    code_list = code_list,
    relation = relation,
    flow = flow,
    add_input = add_input,
    vault_input = vault_input,
    literature = literature,
    write = write
  )
}

# The fields of a place, in the order a fragment writes them, and what a place may name
# inside its file, one at the most: as `FIELDS` and `KINDS` in Python's `places.py`.
MG_PLACE_FIELDS <- c("path", "row", "column", "line", "page", "cell", "computed")
MG_PLACE_KINDS <- c("row", "line", "page", "cell")

# The places `at` names, each as the fragment records it, as Python's `checked_places`: one
# place, a list naming its `path`, or a list of such places; each with its path and one of a
# row, a line, a page and a cell, or none for the whole file (Drug_Japan D30).
mg_places <- function(key, at) {
  if (!is.list(at) || length(at) == 0L) {
    stop("'", key, "': at is a place, list(path = ..., row = 4), or a list of places",
         call. = FALSE)
  }
  # A named list is one place, as a mapping is in Python; a list of places is unnamed.
  given <- if (!is.null(names(at)) && any(nzchar(names(at)))) list(at) else at
  lapply(given, function(place) mg_place(key, place))
}

mg_place <- function(key, place) {
  if (!is.list(place) || is.null(names(place)) || any(!nzchar(names(place)))) {
    stop("'", key, "': a place is a list with its path, list(path = ...)", call. = FALSE)
  }
  unknown <- sort(setdiff(names(place), MG_PLACE_FIELDS), method = "radix")
  if (length(unknown) > 0L) {
    stop("'", key, "': a place has no ", paste(unknown, collapse = ", "), "; it names its ",
         "path and one of row, line, page, cell, or none for the whole file", call. = FALSE)
  }
  path <- place$path
  if (!is.character(path) || length(path) != 1L || is.na(path) || !nzchar(trimws(path))) {
    stop("'", key, "': a place names the input it is in with `path`", call. = FALSE)
  }
  named <- MG_PLACE_KINDS[MG_PLACE_KINDS %in% names(place)]
  if (length(named) > 1L) {
    stop("'", key, "': a place is one ", paste(named, collapse = " or one "), ", not both; ",
         "give a list of places for several", call. = FALSE)
  }
  out <- list(path = path)
  for (kind in c("row", "line", "page")) {
    given <- place[[kind]]
    if (is.null(given)) next
    if (!is.numeric(given) || length(given) != 1L || is.na(given) || !is.finite(given) ||
        given != round(given) || given < 1) {
      stop("'", key, "': a ", kind, " is a whole number from 1, the first, not ",
           paste(format(given), collapse = " "), call. = FALSE)
    }
    out[[kind]] <- as.integer(given)
  }
  column <- place$column
  if (!is.null(column)) {
    if (is.null(out$row)) {
      stop("'", key, "': a column narrows a row; name the row with `row`", call. = FALSE)
    }
    if (!is.character(column) || length(column) != 1L || is.na(column) ||
        !nzchar(trimws(column))) {
      stop("'", key, "': a column is named by its header, as text", call. = FALSE)
    }
    out$column <- column
  }
  cell <- place$cell
  if (!is.null(cell)) {
    if (!is.character(cell) || length(cell) != 1L || is.na(cell) ||
        !grepl("^.+![A-Z]{1,3}[1-9][0-9]{0,6}$", cell)) {
      stop("'", key, "': a cell is written as Excel writes one, \"Sheet1!B4\", not ",
           paste(format(cell), collapse = " "), call. = FALSE)
    }
    out$cell <- cell
  }
  computed <- place$computed
  if (!is.null(computed)) {
    if (!is.logical(computed) || length(computed) != 1L || is.na(computed)) {
      stop("'", key, "': computed is TRUE or FALSE, not ", paste(format(computed),
           collapse = " "), call. = FALSE)
    }
    if (isTRUE(computed)) out$computed <- TRUE
  }
  out[MG_PLACE_FIELDS[MG_PLACE_FIELDS %in% names(out)]]
}

# The refusal of the ledger declared whole by a script that reads it entry by entry, as
# `_LEDGER_READ_BY_ENTRY` in Python.
mg_ledger_read_by_entry <- function(path) {
  paste0(path, " is read entry by entry with literature(), which records the entries read; ",
         "declared whole as well, every entry of it would make these results stale. Take it ",
         "out of the inputs")
}

# The label as given, where it names a file inside the vault's folder as `vault init`
# registers one; refused otherwise. As `vault.checked_label` in Python.
mg_vault_label <- function(label) {
  if (!is.character(label) || length(label) != 1L || is.na(label) || !nzchar(label)) {
    stop("vault_input takes the file's label, its path inside the vault's folder as ",
         "design/vault.yaml registers it", call. = FALSE)
  }
  parts <- strsplit(label, "/", fixed = TRUE)[[1]]
  if (endsWith(label, "/")) parts <- c(parts, "")
  if (grepl("\\", label, fixed = TRUE) || startsWith(label, "/") ||
      (nchar(label) > 1L && substr(label, 2L, 2L) == ":") ||
      any(parts %in% c("", ".", ".."))) {
    stop("vault_input('", label, "'): a label is the file's path inside the vault's folder, ",
         "with forward slashes, as design/vault.yaml registers it: no folder above it, no ",
         "drive and no backslash", call. = FALSE)
  }
  label
}

# What is wrong with a flow's arithmetic, or NULL: the Python `flow_problem`, word for word,
# which G8 also runs on the counts read back from the results. `overlapping` is TRUE, FALSE
# or a list of the step numbers whose reasons overlap.
mg_flow_problem <- function(stages, exclusions, arms, overlapping) {
  for (n in seq_len(length(stages) - 1L)) {
    here <- stages[[n]]
    there <- stages[[n + 1L]]
    reasons <- exclusions[[n]]
    excluded <- here - there
    if (excluded < 0L) {
      return(sprintf("stage %d (%d) is larger than stage %d (%d)", n + 1L, there, n, here))
    }
    if (isTRUE(overlapping) || (is.list(overlapping) && n %in% unlist(overlapping))) {
      if (sum(reasons) < excluded || max(c(reasons, 0L)) > excluded) {
        return(sprintf(
          "the reasons after stage %d (%s) cannot account for the %d excluded, even overlapping",
          n, paste(reasons, collapse = ", "), excluded
        ))
      }
    } else if (sum(reasons) != excluded) {
      return(sprintf("stage %d (%d) less its exclusions (%d) is %d, and stage %d is %d",
                     n, here, sum(reasons), here - sum(reasons), n + 1L, there))
    }
  }
  if (length(arms) > 0L && sum(arms) != stages[[length(stages)]]) {
    return(sprintf("the arms sum to %d, and the last stage is %d", sum(arms),
                   stages[[length(stages)]]))
  }
  NULL
}
