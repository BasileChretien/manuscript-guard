# The outside programs tests/test_oracles.py holds G8's P rule and the GRIM, GRIMMER and
# DEBIT tests to: statcheck (Nuijten and Epskamp; GPL-3) and scrutiny (Jung; MIT). They run
# here, in a process of their own, and nothing of theirs is imported into the package.
#
#   Rscript --vanilla oracles.R <batch.json> <answers.json>
#
# The batch holds sentences for statcheck and means for scrutiny, and the answers are what
# each program says of each, in the same order. statcheck reads each sentence on its own and
# gives every test it finds there, with its settings written out below as statcheck 1.6.1
# has them by default. scrutiny is asked through grim(), grimmer() and debit(), which its
# grim_map(), grimmer_map() and debit_map() map over a data frame: one call a value, so that
# an error is that value's alone. Only scrutiny 1.0.0 or later is asked: its NEWS lists the
# GRIMMER and DEBIT results of 0.6.1 that it put right.
#
# A package missing, or a scrutiny too old, ends the script with status 3 and says which on
# standard output: the test skips.

missing <- function(what) {
  cat("MISSING", what, "\n")
  quit(save = "no", status = 3)
}

if (!requireNamespace("jsonlite", quietly = TRUE)) missing("jsonlite")
arguments <- commandArgs(trailingOnly = TRUE)
batch <- jsonlite::fromJSON(arguments[[1]], simplifyVector = FALSE)

asks_statcheck <- length(batch$sentences) > 0
asks_scrutiny <- length(batch$grim) + length(batch$grimmer) + length(batch$debit) > 0
if (asks_statcheck && !requireNamespace("statcheck", quietly = TRUE)) missing("statcheck")
if (asks_scrutiny) {
  if (!requireNamespace("scrutiny", quietly = TRUE)) missing("scrutiny")
  if (utils::packageVersion("scrutiny") < "1.0.0") {
    missing(paste("scrutiny 1.0.0 or later; this is", utils::packageVersion("scrutiny")))
  }
}

places <- function(printed) {
  parts <- strsplit(printed, ".", fixed = TRUE)[[1]]
  if (length(parts) < 2) 0L else nchar(parts[[2]])
}

# What a call answers: its value, or what it raised, so that one value's error is said as
# that value's.
answered <- function(ask) {
  tryCatch(ask(), error = function(raised) list(raised = conditionMessage(raised)))
}

tests_in <- function(sentence) {
  found <- suppressWarnings(statcheck::statcheck(
    sentence, stat = c("t", "F", "cor", "chisq", "Z", "Q"), OneTailedTests = FALSE,
    alpha = 0.05, pEqualAlphaSig = TRUE, pZeroError = TRUE, OneTailedTxt = FALSE,
    AllPValues = FALSE, messages = FALSE
  ))
  if (is.null(found) || nrow(found) == 0) return(list())
  found <- as.data.frame(found)
  lapply(seq_len(nrow(found)), function(row) {
    one <- found[row, ]
    list(
      test_type = as.character(one$test_type),
      df1 = one$df1,
      df2 = one$df2,
      test_value = one$test_value,
      p_comp = as.character(one$p_comp),
      reported_p = one$reported_p,
      computed_p = one$computed_p,
      error = isTRUE(one$error),
      decision_error = isTRUE(one$decision_error),
      raw = as.character(one$raw)
    )
  })
}

verdict <- function(said) {
  if (is.list(said)) return(said)
  if (length(said) != 1 || is.na(said)) return(NULL)
  isTRUE(said)
}

whole <- "integer"
answers <- list(
  versions = list(
    R = R.version.string,
    statcheck = if (asks_statcheck) as.character(utils::packageVersion("statcheck")),
    scrutiny = if (asks_scrutiny) as.character(utils::packageVersion("scrutiny"))
  ),
  statcheck = lapply(batch$sentences, function(sentence) answered(function() tests_in(sentence))),
  grim = lapply(batch$grim, function(one) verdict(answered(function() {
    scrutiny::grim(as.numeric(one$x), one$n, digits_x = places(one$x),
                   items_averaged = one$items, data_type = whole)
  }))),
  grimmer = lapply(batch$grimmer, function(one) verdict(answered(function() {
    scrutiny::grimmer(as.numeric(one$x), as.numeric(one$sd), one$n, digits_x = places(one$x),
                      digits_sd = places(one$sd), items_averaged = one$items,
                      data_type = whole)
  }))),
  debit = lapply(batch$debit, function(one) verdict(answered(function() {
    scrutiny::debit(as.numeric(one$x), as.numeric(one$sd), one$n, digits_x = places(one$x),
                    digits_sd = places(one$sd), data_type = whole)
  })))
)

writeLines(jsonlite::toJSON(answers, auto_unbox = TRUE, digits = NA, null = "null",
                            na = "null"),
           arguments[[2]], useBytes = TRUE)
