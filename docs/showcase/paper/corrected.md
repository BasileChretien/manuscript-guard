---
title: "Exemplamine and falls needing hospital care in adults aged 65 years or over: an active-comparator, new-user cohort study"
author: "The manuscript-guard project (an invented example: no real authors)"
---

**Invented example.** This is not a real study. The drugs, the database, the people and every result are made up, and this is the corrected version: the mistakes put into the first version on purpose, to show what manuscript-guard's audit finds and what it misses, are put right. See docs/showcase.md at https://github.com/BasileChretien/manuscript-guard.

# Abstract

**Background.** Exemplamine and comparadol are two hypnotics prescribed to older adults for insomnia. Whether exemplamine carries a higher risk of falls than comparadol is not known.

**Methods.** We followed new users aged 65 years or over in the Example Regional Health Database, 2019 to 2023, for 12 months after their first dispensing. The outcome was a fall needing hospital care. Risk ratios were adjusted by Mantel–Haenszel stratification.

**Results.** Of 1,783 new users, 663 started exemplamine and 1,120 comparadol. A fall needing hospital care occurred in 14.2% and 9.3% of them (adjusted risk ratio 1.47, 95% CI 1.13 to 1.90).

**Conclusions.** Starting exemplamine rather than comparadol was associated with more falls needing hospital care in the following year.

# Introduction

Falls are among the most common reasons older adults need hospital care, and drugs that act on sleep and alertness are among the causes that can be changed. Exemplamine and comparadol are both prescribed for insomnia in older adults. Exemplamine has the longer half-life, which could leave more sedation the next morning.

Studies in large health databases have been used to compare drugs in older adults [1], but none has compared these two. Comparing new users of one drug with new users of another prescribed for the same reason limits confounding by indication, and avoids the bias of including people who have taken a drug for years [2].

We compared the risk of a fall needing hospital care in the 12 months after a first prescription of exemplamine or of comparadol in adults aged 65 years or over.

# Methods

## Design and data

This was a cohort study of new users in the Example Regional Health Database, which holds the prescriptions dispensed to the residents of an invented region and their hospital stays. We report it as the STROBE statement recommends [3].

## Participants

We included people aged 65 years or over with a first dispensing of exemplamine or comparadol between 1 January 2019 and 31 December 2022, and no dispensing of either drug in the 12 months before. We excluded people with missing data on sex, diabetes, smoking or an earlier fall. Follow-up started at the first dispensing and lasted 12 months.

## Outcome and covariates

The outcome was a first hospital stay or emergency visit coded as a fall. The covariates were age, sex, diabetes, smoking, a fall needing care in the previous year and the number of medicines dispensed in the previous 3 months.

## Statistical analysis

We described the two groups, and the balance between them, with standardized mean differences [4]. We compared the risk of the outcome with risk ratios and their 95% confidence intervals, crude and adjusted for age group and sex by Mantel–Haenszel stratification, with the variance of Greenland and Robins [5]. We tested the difference in risk between the two drugs, and between women and men, with Pearson's chi-square test. To judge how strong an unmeasured confounder would have to be to explain the result away, we computed the E-value [6].

In a random sample of 13 exemplamine users and 15 comparadol users, a telephone questionnaire scored adherence from 0 to 10, as a whole number. The analyses were done in Python.

# Results

Of 2,431 people identified, 178 were under 65 years of age and 300 had used one of the drugs in the previous year, which left 1,953 eligible. Of these, 170 had missing data, and 1,783 were analysed: 663 who started exemplamine and 1,120 who started comparadol.

Exemplamine users were older than comparadol users (mean age 78.0 and 76.9 years) and more often aged 85 or over (Table 1). The other characteristics were balanced, with standardized differences below 0.1.

A fall needing hospital care occurred in 94 of 663 (14.2%) exemplamine users and 104 of 1,120 (9.3%) comparadol users (Table 2). The crude risk ratio was 1.53 (95% CI 1.18 to 1.98), and the adjusted risk ratio 1.47 (95% CI 1.13 to 1.90). The difference in risk between the drugs was unlikely to be due to chance (χ²(1) = 10.10, P = 0.001), and the risk did not differ between women and men (χ²(1) = 2.54, P = 0.11). The E-value was 2.29 for the adjusted risk ratio and 1.51 for its lower confidence limit. Figure 1 shows the share of each group with a fall over the 12 months.

In the questionnaire sample, the mean adherence score was lower with exemplamine than with comparadol (Table 3).

# Discussion

In this cohort of new users aged 65 years or over, people who started exemplamine had about one and a half times the risk of a fall needing hospital care in the next year, compared with people who started comparadol. Adjustment changed the estimate little.

The longer half-life of exemplamine could explain the difference, through sedation the morning after a dose. The lower adherence score with exemplamine suggests that some users took it irregularly, though the sample was small.

The design compares people at the same point in their treatment and treated for the same reason. The database records only the falls that led to hospital care, so milder falls were missed. Confounding by frailty is possible: an unmeasured confounder would need a risk ratio of 2.29 with both the drug and the outcome to explain the result away. Missing data excluded 170 people, and the questionnaire reached only 28.

Older adults who started exemplamine had more falls needing hospital care than those who started comparadol. Until a randomized comparison is made, prescribers could prefer comparadol for people at risk of falls.

# Declarations

**Funding.** None. **Competing interests.** None: the study is invented. **Data availability.** The data are simulated by `analysis.py`, in docs/showcase/ of the manuscript-guard repository.

# Tables

**Table 1.** Characteristics of the new users at their first dispensing

| | Exemplamine (n = 663) | Comparadol (n = 1,120) | Standardized difference |
|:--|--:|--:|--:|
| Age, years, mean (SD) | 78.0 (7.1) | 76.9 (6.8) | 0.17 |
| Age group, n (%) | | | |
| 65–74 | 227 (34.2) | 445 (39.7) | −0.11 |
| 75–84 | 307 (46.3) | 520 (46.4) | 0.00 |
| 85 or over | 129 (19.5) | 155 (13.8) | 0.15 |
| Women, n (%) | 394 (59.4) | 702 (62.7) | −0.07 |
| Diabetes, n (%) | 162 (24.4) | 265 (23.7) | 0.02 |
| Fall needing care in the previous year, n (%) | 110 (16.6) | 184 (16.4) | 0.00 |
| Smoking, n (%) | | | |
| Never | 382 (57.6) | 594 (53.0) | 0.09 |
| Former | 212 (32.0) | 383 (34.2) | −0.05 |
| Current | 69 (10.4) | 143 (12.8) | −0.07 |
| Medicines in the previous 3 months, mean (SD) | 4.2 (2.2) | 4.0 (2.1) | 0.06 |

**Table 2.** Falls needing hospital care in the 12 months after the first dispensing

| | Exemplamine | Comparadol |
|:--|--:|--:|
| Users | 663 | 1,120 |
| Falls needing hospital care, n (%) | 94 (14.2) | 104 (9.3) |
| Crude risk ratio (95% CI) | 1.53 (1.18 to 1.98) | 1 (reference) |
| Adjusted risk ratio (95% CI)^a^ | 1.47 (1.13 to 1.90) | 1 (reference) |
| E-value (for the lower confidence limit) | 2.29 (1.51) | |

^a^ Mantel–Haenszel, stratified by age group and sex.

**Table 3.** Adherence score in the questionnaire sample

| | Exemplamine (n = 13) | Comparadol (n = 15) |
|:--|--:|--:|
| Adherence score (0–10), mean (SD) | 5.46 (1.56) | 7.07 (1.16) |

# Figure

![**Figure 1.** Cumulative share of the new users with a fall needing hospital care, by days since the first dispensing.](../figures/figure1.png){width=5in}

# References

1. Schneeweiss S, Avorn J. A review of uses of health care utilization databases for epidemiologic research on therapeutics. J Clin Epidemiol. 2005;58(4):323-337. doi:10.1016/j.jclinepi.2004.10.012
2. Lund JL, Richardson DB, Stürmer T. The active comparator, new user study design in pharmacoepidemiology: historical foundations and contemporary application. Curr Epidemiol Rep. 2015;2(4):221-228. doi:10.1007/s40471-015-0053-5
3. von Elm E, Altman DG, Egger M, Pocock SJ, Gøtzsche PC, Vandenbroucke JP. The Strengthening the Reporting of Observational Studies in Epidemiology (STROBE) statement: guidelines for reporting observational studies. Lancet. 2007;370(9596):1453-1457. doi:10.1016/S0140-6736(07)61602-X
4. Austin PC. An introduction to propensity score methods for reducing the effects of confounding in observational studies. Multivariate Behav Res. 2011;46(3):399-424. doi:10.1080/00273171.2011.568786
5. Greenland S, Robins JM. Estimation of a common effect parameter from sparse follow-up data. Biometrics. 1985;41(1):55-68. doi:10.2307/2530643
6. VanderWeele TJ, Ding P. Sensitivity analysis in observational research: introducing the E-value. Ann Intern Med. 2017;167(4):268-274. doi:10.7326/M16-2607
