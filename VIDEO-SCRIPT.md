# Two-minute video script

Record the screen: the results table on one side, a fixture diff on the other. Speak it, do not read it word for word. Target 110 to 130 seconds.

---

**0:00 to 0:20, what this is**

"I built a small benchmark for AI code reviewers. Six pull requests, each one carrying a single planted defect, a different class each time: a race condition, a missing ownership check, an unhandled payment failure, an N plus one query, a missing bounds check, and a timezone boundary bug. Every reviewer gets the same six diffs, and I score what each one found."

**0:20 to 0:45, how it is scored**

"Four numbers per reviewer. Detection, split by defect class, because a tool that only finds style problems looks fine on a total. False positives per hundred changed lines, because a reviewer that comments on everything catches everything. Tokens and seconds per review. And stability: each fixture runs three times, so a finding that shows up once is reported as one out of three instead of being counted as a capability."

**0:45 to 1:05, the result that surprised me**

> **SLOT: one sentence, in your own words, naming the result that surprised you and why. Fill this only after the real run, and only with something the table actually shows. If the run produced nothing surprising, say the honest version instead: "the thing I did not expect was how differently the two reviewers split on the same class", and point at the row.**

**1:05 to 1:30, where I disagreed with the tool**

> **SLOT: this one has to be yours. Pick a finding Proofline gave that you judged wrong, say what it flagged, why you disagreed, and what you did about it: fixed the code anyway, or left it and said why. Two or three sentences. This is the part an interviewer will push on, so it should be a real disagreement you can defend, not a compliment.**

**1:30 to 1:50, why this approach**

"I chose the benchmark route rather than a feature on the CLI because I wanted a number I could defend, not a change I could describe. It also reuses what I already do: on a RAG pipeline I built, I measured faithfulness instead of assuming the answers were good, and this is the same habit pointed at reviewers. The harness is tested, the labels point at lines the diffs actually added, and the README says what six fixtures cannot prove."

**1:50 to 2:00, close**

"The pull request is open with the method, the table and the limits. The harness runs against any reviewer that can print JSON, so the comparison is repeatable rather than a one-off."
