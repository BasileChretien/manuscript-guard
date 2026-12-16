#' Record what a figure script rendered
#'
#' Mirrors `manuscript_guard.render.record` in the Python package, and writes the same file
#' byte for byte where the inputs are the same: `<stem>.render.json` beside the first output,
#' holding the script's name and digest and each output's digest, and, in a project, the
#' script's path from its root and the commit checked out when it was drawn, which a build
#' reads to link the figure to the script at that commit; drawn again with the same script and
#' outputs, a record naming a commit that is HEAD or an ancestor of it and still holds the
#' script is left as it is. G3 reads it to know that a
#' raster beside a vector of the same name came out of the same run, and skips the raster
#' only then; without it, the PNG beside a PDF or an SVG drawn from R is reported
#' `figure-render-unproven`. The R package had no such call, and the finding's hint named a
#' Python one (Drug_Japan D8).
#'
#' The script is named by its path, as `mg_emitter()` takes it: R has no `__file__`.
#'
#' @param script Path to the figure script that drew the outputs, e.g.
#'   `"figures/forest.R"`.
#' @param ... Paths of everything the script rendered of one figure: one stem, several
#'   formats, e.g. `"figures/forest.pdf", "figures/forest.png"`.
#' @return The manifest's path, invisibly.
#' @examples
#' \dontrun{
#' pdf("figures/forest.pdf"); print(plot); dev.off()
#' png("figures/forest.png", width = 2000, height = 1200, res = 300); print(plot); dev.off()
#' mg_record("figures/forest.R", "figures/forest.pdf", "figures/forest.png")
#' }
#' @export
mg_record <- function(script, ...) {
  outputs <- as.character(unlist(list(...)))
  if (length(outputs) == 0) {
    stop("mg_record() needs at least one rendered file", call. = FALSE)
  }
  missing <- outputs[!file.exists(outputs)]
  if (length(missing) > 0) {
    stop("not written yet: ", paste(basename(missing), collapse = ", "), call. = FALSE)
  }
  paths <- normalizePath(outputs, winslash = "/", mustWork = TRUE)
  called <- enc2utf8(basename(paths))
  stems <- unique(vapply(called, mg_stem, "", USE.NAMES = FALSE))
  if (length(stems) != 1) {
    stop("one manifest describes one figure, but these have different stems: ",
         paste(sort(stems, method = "radix"), collapse = ", "), call. = FALSE)
  }

  script_path <- normalizePath(script, winslash = "/", mustWork = TRUE)
  # Sorted by name as Python sorts text, code point by code point: radix sorts by the bytes of
  # UTF-8, in the same order, whatever the locale.
  order <- order(called, method = "radix")
  digests <- vapply(paths[order], function(p) digest::digest(file = p, algo = "sha256"), "")
  entries <- paste0("    ", mg_json_text(called[order]), ": ", mg_json_text(digests))
  # In a project, the script's path from its root and the commit checked out, as Python's
  # `render.record` writes them, which a build reads to link the figure to the script at
  # that commit. Outside one, the script's name alone, as before.
  where <- mg_render_where(script_path)
  json <- paste0(
    "{\n",
    '  "schema": "manuscript-guard/render/1",\n',
    '  "rendered_by": ', mg_json_text(enc2utf8(basename(script_path))), ",\n",
    where$path,
    '  "rendered_by_sha256": ', mg_json_text(mg_source_digest(script_path)), ",\n",
    where$vcs,
    '  "outputs": {\n',
    paste(entries, collapse = ",\n"), "\n",
    "  }\n",
    "}"
  )
  path <- file.path(dirname(paths[1]), paste0(stems, ".render.json"))
  # Left as it is where it already says this but for the commit, and that commit still holds
  # the script, as Python's `record` leaves it: a run that draws the same figure after another
  # commit changes no file.
  if (!mg_drawn_as_recorded(path, paste0(json, "\n"), where$root, where$script)) {
    mg_write_lf(json, path)
  }
  invisible(path)
}

#' Whether the record at `path` already says `text` but for the block naming the commit, as
#' Python's `render._drawn_as_recorded` reads it: one naming a commit is kept only where git
#' says that commit is HEAD or an ancestor of it and holds the script as it is now
#' (`mg_git_holds`), and one naming none only where `text` names none either
#' @noRd
mg_drawn_as_recorded <- function(path, text, root, script) {
  if (!file.exists(path)) return(FALSE)
  # A file that cannot be read, or holds a byte R's text cannot, is no record to keep.
  old <- tryCatch(rawToChar(readBin(path, "raw", file.size(path))), error = function(e) NULL)
  if (is.null(old)) return(FALSE)
  old <- gsub("\r\n", "\n", old, fixed = TRUE, useBytes = TRUE)
  block <- '  "vcs": \\{\n(?:    [^\n]*\n)*?  \\},\n'
  if (!identical(charToRaw(sub(block, "", old, perl = TRUE, useBytes = TRUE)),
                 charToRaw(sub(block, "", enc2utf8(text), perl = TRUE, useBytes = TRUE)))) {
    return(FALSE)
  }
  found <- regmatches(old, regexpr(block, old, perl = TRUE, useBytes = TRUE))
  if (length(found) == 0) return(!grepl(block, text, perl = TRUE, useBytes = TRUE))
  # The commit is read only as a commit's name can be written, so nothing else reaches git.
  sha <- regmatches(found, regexec('\n    "sha": "([0-9a-f]{40}|[0-9a-f]{64})",?\n', found,
                                   perl = TRUE))[[1]]
  if (length(sha) < 2 || is.null(root) || is.null(script)) return(FALSE)
  mg_git_holds(root, sha[2], script)
}

#' Whether commit `sha` is HEAD or an ancestor of it, and holds `script`, a path from `root`,
#' as it is in the working tree, as `git diff` compares them, with git's own settings and
#' attributes: the three questions Python's `render._holds` asks git
#' @noRd
mg_git_holds <- function(root, sha, script) {
  mg_git_ok(root, c("merge-base", "--is-ancestor", sha, "HEAD")) &&
    mg_git_ok(root, c("cat-file", "-e", shQuote(paste0(sha, ":./", script)))) &&
    mg_git_ok(root, c("--literal-pathspecs", "diff", "--quiet", sha, "--", shQuote(script)))
}

#' Whether git, run at `root`, exits with no error; FALSE where it cannot be run
#' @noRd
mg_git_ok <- function(root, args) {
  status <- tryCatch(
    suppressWarnings(system2("git", c("-C", shQuote(root), args), stdout = FALSE,
                             stderr = FALSE)),
    error = function(e) 127L
  )
  identical(as.integer(status), 0L)
}

#' The lines of a render record that say where the script is: its path from the project's
#' root, and the commit checked out there, as Python's `render.record` writes them
#'
#' Each is "" where it has nothing to say: a script in no project, or a project in no
#' repository. The commit, whether the tree differs from it and the branch are read as the
#' emitter reads them for a results fragment. `root` and `script`, the project's root and the
#' script's path from it, are what `mg_drawn_as_recorded` asks git about.
#' @noRd
mg_render_where <- function(script_path) {
  root <- tryCatch(mg_find_root(dirname(script_path)), error = function(e) NULL)
  if (is.null(root)) return(list(path = "", vcs = ""))
  prefix <- paste0(sub("/$", "", root), "/")
  if (!startsWith(script_path, prefix)) return(list(path = "", vcs = ""))
  script <- enc2utf8(substring(script_path, nchar(prefix) + 1L))
  path <- paste0('  "rendered_by_path": ', mg_json_text(script), ",\n")
  sha <- mg_git(root, c("rev-parse", "HEAD"))
  if (is.null(sha)) return(list(path = path, vcs = "", root = root, script = script))
  dirty <- !is.null(mg_git(root, c("status", "--porcelain")))
  branch <- mg_git(root, c("rev-parse", "--abbrev-ref", "HEAD"))
  fields <- c(paste0('    "sha": ', mg_json_text(sha)),
              paste0('    "dirty": ', if (dirty) "true" else "false"))
  if (!is.null(branch)) fields <- c(fields, paste0('    "branch": ', mg_json_text(branch)))
  vcs <- paste0('  "vcs": {\n', paste(fields, collapse = ",\n"), "\n  },\n")
  list(path = path, vcs = vcs, root = root, script = script)
}

#' A file name without its last suffix, as Python's `Path.stem` gives it
#'
#' A name whose only point opens it, `.hidden`, or closes it, `forest.`, has no suffix.
#' @noRd
mg_stem <- function(name) {
  points <- gregexpr(".", name, fixed = TRUE)[[1]]
  last <- points[length(points)]
  if (last > 1 && last < nchar(name)) substr(name, 1, last - 1) else name
}

#' Text as Python's `json.dumps(..., ensure_ascii=False)` writes it
#'
#' A quotation mark and a backslash escaped, the five control characters JSON names by a
#' letter so named, every other below a space as `\u00xx` in lower case, and the rest as it
#' is, in UTF-8. Written here rather than by jsonlite, whose escapes differ, so that the
#' manifest is the Python one's byte for byte.
#' @noRd
mg_json_text <- function(text) {
  vapply(enc2utf8(text), function(one) {
    chars <- strsplit(one, "", useBytes = FALSE)[[1]]
    named <- c("\"" = "\\\"", "\\" = "\\\\", "\b" = "\\b", "\f" = "\\f", "\n" = "\\n",
               "\r" = "\\r", "\t" = "\\t")
    out <- vapply(chars, function(char) {
      if (char %in% names(named)) return(named[[char]])
      code <- utf8ToInt(char)
      if (length(code) == 1 && code < 32) return(sprintf("\\u%04x", code))
      char
    }, "", USE.NAMES = FALSE)
    enc2utf8(paste0("\"", paste(out, collapse = ""), "\""))
  }, "", USE.NAMES = FALSE)
}
