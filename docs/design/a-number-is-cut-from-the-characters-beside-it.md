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
the number.

**A character that multiplies the number stays in it too.** "46万" is 460,000: cut to 46, it was
found in outputs that hold 46, and `bind` could have written the 46 of the analysis in its place. It
is now one number, found where the outputs print "46万" and named everywhere else. Where the
character opens another word that `text/east_asian.py` lists, it multiplies nothing: "5千克" is 5 kg,
"43千道尔顿" 43 kDa, "SGLT2억제제" an inhibitor. The words "成" opens have no end, "2成分", "3成骨细胞",
so for a tenth what may follow it is listed. A list has misses, and Known gaps names some. Nor is a
name multiplied, "L929成纤维细胞" or "CA125만": after a letter and up to four digits the number is a
name's.

**Everything that reads a number cuts it there** (`text/east_asian.py`). The paper is read by its
atoms, and the outputs and the Abstract by a pattern, over a text with a space in the place of each
other character (`numerals`): with "，" made a plain comma, a log's "12，15，18例" was 121518, and
the right 12, 15 and 18 of a paper in English were in no output. What a project declares is held
to the characters beside the number as well, since it is declared as it is written: a term of
paper.yaml, "2型糖尿病", is looked for in the text round the 2, and a figure's label or a value's
display, "2019年", is held to all that is typed against the 2019, with the marks at its ends or
without: "对照组（n=60）" is declared with its last bracket, and "2019年" is drawn with a comma after it.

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
