# Figures get three checks, not one

A figure is the easiest place for a stale number to survive: rendered once, looked at
rather than read, and never touched by a prose check. So it is checked three ways.

**The rendered output.** Numeric text in the figure's text layer must match a results
display string or classify as prose would. Axis ticks are declared per figure in
`<name>.guard.yaml`.

**The source.** The classifier runs over the figure script itself, because output checking
alone leaves a hole that is invisible from either side: a script that reads the results
*and also* types one annotation passes the output check, since the typed number equals the
right value today, and passes any script-level check, since the script does read the
results. Two rules apply. Numbers inside string literals are judged exactly as prose, so
`"95% CI"` passes and `"ROR 3.84"` does not. Numbers in code are judged by syntactic
position: a number under a presentation parameter or inside a plotting call is layout,
anything else is a candidate claim. The context comes from a small two-language lexer that
tracks the bracket stack, so `scale_y_log10(breaks = c(0.5, 1, 2))` gives each number the
chain `c > breaks > scale_y_log10` and one lookup settles it.

The presentation list is deliberately narrow. `x`, `y`, `n` and `digits` are **not** on it,
because allowing bare coordinates would allow `data.frame(x = c(1, 2, 3))` — data typed
into a figure script, which gets its own error message.

Three readings are neither drawn nor data, and pass whatever surrounds them, as the
bisphosphonates paper's R figures showed (2026-11-26). A string that is, whole, one of R's
colour names with digits in an R script (`"grey50"`, `"steelblue4"`: grey and gray 0 to 100,
and a `grDevices::colors()` name followed by 1 to 4, in any case), or matplotlib's `"C0"`,
`"C1"` and so on in a Python one, names a colour. A number that is the whole subscript of a
bracket after a name, a call or another subscript (`edges[1]`, `fits[[2]]`, `edges[-1]`), and
not after a keyword (`x in [3]`, `return [3]`), unless the word is a field's (`d$class[1]`),
is an index. A zero compared by `==` or `!=` with a process's exit status is the test of
whether it failed: a name the script assigns, at the top level or inside braces (a
function's body, `local({ })`, `tryCatch({ })`) but not as a call's argument, from
`system2()`, `system()`, `os.system()` or `subprocess.call()`, or from a `.returncode` or a
run's `$status`; a run being processx's `run()`, with its package or without, sys's
`exec_internal()`, or callr's `rcmd()`, `rcmd_safe()` or `rscript()`; and any of those
written in place. A `$status` of anything else, a data frame's column, is read as before.

Three more came from the Drug_Japan paper's figures (D12, D42; 2026-12-10). A string in the
pattern of a regular expression's call names what is matched, at any depth (`grep(paste0("^",
key, "[0-9]+$"), x)`): base R's `grep()` family and `strsplit()`, stringr's `str_*()` calls
that take a pattern and Python's `re` functions, each argument found by its name or by its
place in the call's documented signature, as R and Python find it. The replacement of
`sub("x", "5 cases", s)` and the string it is matched against are read as before. A string
that is, whole, an R line type's dash pattern (2, 4, 6 or 8 hexadecimal digits, `"22"`,
`"4212"`) passed under `linetype =` or among the `values` of a `scale_linetype_*()` call sets
how a line is drawn. In a data constructor, a column named for a parameter that is never data
(`hjust`, `vjust`, `angle`, `nudge_x`, `nudge_y`, `lineheight`) is layout, as it is when passed
to a geom; `size` and `colour` stay data, being often mapped, and so does the `2` of `(a + b) /
2`. A data constructor called by its module, `pd.DataFrame()`, `polars.Series()` or R's
`tibble::tibble()`, is the bare one, so a number typed into it is data inside a plotting call
too (Basile, 2026-12-10). For these the lexer quotes R's backticked names, `` `[` `` and `` `my var` ``, as one name
(D9: read a character at a time, the `[` opened a call that never closed), and `numbers_in`
records which argument of each enclosing call a literal sits in.

A rendered SVG's `<style>` and `<script>` draw nothing either, so their text is not read as
the figure's (svglite writes `stroke-miterlimit: 10.00` in every one); the blind check still
reads them, for a name.

**The marks the script computes.** Labels drawn from the results say nothing about the marks.
`sns.barplot` draws a bootstrap 95% interval of the mean unless told not to, with no seed;
`stat_summary` draws a mean and its standard error, `geom_smooth` a fitted line and its
band, `geom_jitter` a jitter from a seed drawn at random. None of these passes through the
results file: the interval drawn can differ from the one the text quotes, it ignores the
clustering the analysis accounted for, and where it is random it changes at every render,
so the figure's review goes stale each time. The script itself does the same when it takes
a spread with numpy's `std`, which divides by n where pandas and R divide by n - 1, samples
rows, draws at random with no seed, or drops the rows with a missing value. Each such call
in `data/figure_estimates.yaml`, with what it does as its library's own reference page says,
is a warning (`figure-estimates`) unless an argument turns it off (`errorbar=None`), its
seed or divisor is given (`seed=`, `ddof=`), a seed set in the script settles a random one,
or the figure's `<name>.guard.yaml` gives a reason under `allow_estimates`. A jitter given
to a geom by name, `position = "jitter"`, is one as `position_jitter()` is. An R Markdown
or Quarto script is read by the chunks it runs, each in its own language, for its numbers
as for its estimates and its bars; its prose and the blocks it only shows are not code
(Basile, 2026-12-14).

**Bars of means with no points.** A bar graph of continuous data hides how the data are
spread: an outlier, two clusters and three observations can each give the same bar
(Weissgerber, Milic, Winham and Garovic, PLoS Biol 2015;13:e1002128; their review of 703
physiology papers found small samples of continuous data shown mostly as bars). Barzooka
finds such bars in a published PDF; a figure's script says how they were drawn. So
`gates/figure_bars.py` reads the script's calls as `figure_estimates` does, against
`data/figure_bars.yaml`, which sorts them into four kinds: a bar the plot computes as a mean
(`sns.barplot`, `catplot(kind="bar")`, `stat_summary(geom = "bar")`, `geom_bar(stat =
"summary")`, in ggplot2 and plotnine), a bar drawn from the values it is given (`ax.bar`,
`frame.plot.bar`, `geom_col`, `geom_bar(stat = "identity")`), a layer of error bars
(`geom_errorbar` and its kin), and a layer of points (`geom_point`, `geom_jitter`,
`geom_dotplot`, `geom_beeswarm`, `geom_quasirandom`, `geom_sina`, `sns.stripplot`,
`sns.swarmplot`, `ax.scatter`). A bar of means, with no points anywhere in the script, is a
warning (`figure-bars-of-means`). Where the call computes no interval (seaborn's
`errorbar=None`, or `ci=None`), nothing in the script shows that a group holds more than one
row, and a table of one row a group draws the values it holds, so it is a note under the
same code. A bar of given values with error bars on it, by its own `yerr=` or `xerr=` or a
layer of error bars of the same plot, and no points, is a note (`figure-bars-with-errors`):
it may be a proportion and its interval, which is right (Basile, 2026-11-12). The same plot
is the one `+` chain, a ggplot() or plotnine expression, the bar is a layer of: an interval
drawn on another plot in the script puts no error bar on the bar (round 1 of #648). A bar of counts with no error bars says nothing. It is a module of its
own because it judges the script as a whole, where an estimate is a finding by itself, and a
reason in the figure's guard file under `allow_bars` stands both down: one sentence, since
the finding is about the figure and not one call.

**A human or model reading the picture (G10).** Gate G10 requires a current review record
per figure. See below.

What a program shows of it is what G10 found (`review --figures`, `figures_told.py`): one function
reads a figure's record (`gates.figure_review.read_figure`), and both the gate and the data ask it.
Beside it goes what somebody needs who looks at the picture: its legend, the paragraph under it or
the caption of the float that holds it, and its alternative text, each with its values as they print.
Where a float holds two figures or two captions, no legend is given: a legend shown under the wrong
picture would have someone say that the caption does not agree with the figure. For the same reason
"Figure 1 shows ..." under a picture is no legend, though G4, which only counts words, counts it.

A person's reading of a figure can come whole too (`review --finished` with a FILE of that kind, and
`figure/finish` of `serve`; `finished_figure`), for the reasons a reading of the manuscript can
([review-panels-the-record-is-the-contract.md](review-panels-the-record-is-the-contract.md)). It
carries the digest of the picture its reader was shown, and another picture is refused. Two things
are its own. Each of the seven questions needs an answer in the reader's words: `--record-figure`
leaves the questions themselves in the record, as a list of what is left to do, and one sent back as
its own answer is a tick. And the figure is named by the path `review --figures` gives, since two
folders of `figures/` can each hold a `forest.svg`.

A figure is read again when it is drawn again, or when somebody else looks at it, and both readings
are kept (Basile, 2026-12-31; `earlier_readings`). The newest is `<name>.review.yaml`, as ever, so
that everything which reads a figure's review reads the one that counts. The one before it is
`<name>.earlier-1.review.yaml`, byte for byte, with the author's reply to it. The other way round,
the new reading under a new name, would have had each of those readers, and each older copy of the
tool, choose between them. The name still ends in `.review.yaml`: a deposit leaves it out, and a
model that made it is still in the AI-use statement. A form that nobody finished is not put aside:
it would stand on record as a reading, by a person who has not looked.

The copy is made first, and is never taken away again, even where the new reading is then not filed.
Two programs can file over one reading, and the second, which finds the copy there and makes none,
goes by it. Until a new reading is filed, the copy is of the one the figure still has, so nothing
tells it as an earlier one.
