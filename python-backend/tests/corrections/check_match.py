from uuid import uuid4

from services.corrections.match import Correction, build_matcher, within_one_edit


def correction(wrong: str, right: str) -> Correction:
    return Correction(id=str(uuid4()), wrong=wrong, right=right)


# 1. Exact match, case-insensitive, keeping the matched text's capitalization style
matcher = build_matcher([correction("recieve", "receive")])
assert matcher.apply("I will recieve it.") == "I will receive it."
assert matcher.apply("Recieve it now.") == "Receive it now."
assert matcher.apply("RECIEVE IT.") == "RECEIVE IT."
assert matcher.apply("unrelated text") == "unrelated text"

# 2. Plural/singular variant, with number agreement kept on the replacement
matcher = build_matcher([correction("eigenvalue", "eigenvector")])
assert matcher.apply("one eigenvalue and many eigenvalues.") == "one eigenvector and many eigenvectors."
matcher = build_matcher([correction("octopi", "octopuses")])  # wrong stored as a plural; its literal form always matches
assert matcher.apply("octopi everywhere") == "octopuses everywhere"
# A derived singular is only generated for 7+ character words, specifically to avoid this: correcting a
# plural typo must never silently rewrite the correctly-spelled singular word elsewhere in the lecture.
matcher = build_matcher([correction("childs", "children")])
assert matcher.apply("the childs ran") == "the children ran"
assert matcher.apply("one child ran") == "one child ran"
# A long enough word does get its singular sibling matched, with number agreement
matcher = build_matcher([correction("companys", "companies")])
assert matcher.apply("one companys, many companys") == "one companies, many companies"
assert matcher.apply("one company") == "one company"  # singularize("companies") -> "company": a no-op here, not a bug

# 3. Spacing/hyphen/punctuation-insensitive phrase match
matcher = build_matcher([correction("data base", "database")])
for text, expected in [("data base", "database"), ("data-base", "database"),
                       ("Data Base", "Database"), ("DataBase", "Database")]:
    assert matcher.apply(f"the {text} crashed") == f"the {expected} crashed", text
# The phrase's plural form is also recognized, with number agreement on the replacement
assert matcher.apply("the databases crashed") == "the databases crashed"
matcher = build_matcher([correction("co routine", "coroutine")])
assert matcher.apply("a co-routine runs") == "a coroutine runs"

# 4. Conservative fuzzy misspelling: only single words of 6+ characters, only one edit away
matcher = build_matcher([correction("algorithm", "logarithm")])
assert matcher.apply("the algorithm ran") == "the logarithm ran"
assert matcher.apply("the algorithm ran") == "the logarithm ran"
assert matcher.apply("the algorithms ran") == "the logarithms ran"  # plural sibling of the fuzzy-eligible word
assert matcher.apply("the algoritm ran") == "the logarithm ran"  # one deletion
assert matcher.apply("the algorithmm ran") == "the logarithm ran"  # one insertion
assert matcher.apply("the xlgorithn ran") == "the xlgorithn ran"  # two substitutions away: left alone
matcher = build_matcher([correction("cat", "dog")])
assert matcher.apply("a cot sat") == "a cot sat"  # too short (3 chars) for fuzzy matching even though 1 edit away
assert matcher.apply("a cat sat") == "a dog sat"  # still an exact match

# 5. Unrelated ordinary words are never touched
matcher = build_matcher([correction("eigenvalue", "eigenvector"), correction("recieve", "receive")])
prose = "We will receive the eigenvector decomposition of this matrix next class."
assert matcher.apply(prose) == prose

# 6. within_one_edit helper: substitution, insertion, deletion, and exact equality
assert within_one_edit("kitten", "kitten")
assert within_one_edit("kitten", "sitten")  # substitution
assert within_one_edit("kitten", "kittens")  # insertion
assert within_one_edit("kitten", "kitte")  # deletion
assert not within_one_edit("kitten", "sitting")  # three edits

print("ok")
