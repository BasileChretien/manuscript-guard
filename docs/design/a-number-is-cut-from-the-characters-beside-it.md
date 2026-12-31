# A number is cut from the Chinese, Japanese or Korean beside it

A number ran from one space to the next. Chinese and Japanese put none between words, so
"在120名参与者中，46名好转，比值比为1.82（95%" was one number to `audit`, in no output, with four
right numbers in it. With 47 for 46 the report was the same, word for word: a report on such a
paper said nothing. In `check`, a sentence with every result bound failed on what stood beside the
bindings. Korean puts spaces between its words and none between a number and the particle or the
counter after it, "46명이", and fared the same.

A number now ends at a character of these scripts, as it ends at a space, and at a full-width mark,
"（" or "，". A mark that is part of the number stays in it: the sign of "－0.51", the point of
"１．８２", the "％" of "38.3％", and the comma of thousands where the digits are full width too.
After plain digits the full-width comma is a clause's or a list's, "分别为12，15，18例", and ends
the number. The audit reads the outputs with the same boundary, and full-width digits, signs and
points as the plain ones (`text/east_asian.py`).

**The rules see two texts.** A rule in English finds a word's edge with `\b`, and Unicode sees none
between "の" and "95%", so "参加者の95% CI" was no interval's level; and with the characters read as
spaces, "grade为3" would be the label "grade 3". So a rule in English is shown an edge in place of
each character, which is no letter, no digit and no space. A rule written for these languages
(`east_asian: true`) is shown the words. A project's own rule is shown the text as it is written.
Each text is as long as the paper's, so a place in one is the same place in the others, and a paper
that holds none of these characters is read as it was.

**Two rules know their words**, for two numbers stand in every results section: the level of an
interval, "95%置信区间", "95％信頼区間", "95% 신뢰구간", and a pointer to a table or a figure, "见表1",
"図2", "표 1". The level stands straight before the interval's name, or with the one particle that
joins them, so 95% of the patients is a result. The character of a table ends other words too,
"代表3个中心" is 3 centres represented, so the pointer's word starts after no other Han character
but the few that lead to a table, and no counter follows its number.

What is not read is under "The gates read English text" in Known gaps: numbers in Chinese numerals,
the other words that set a number aside in English, the pointer's target, the count of words, and
Thai.
