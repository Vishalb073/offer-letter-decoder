"""Finds risky clauses (notice period, bond, relocation) and decides how serious they are.

Finding and judging are kept apart: find_clauses reads the letter, clause_flags applies the limits in rules.json.
Each pattern below has a comment with an example of what it is for.
"""

import re

from app.calculator import load_rules
from app.durations import Duration, find_durations
from app.models import ClauseHit, Document, Flag, ParsedSalary
from app.salary_parser import MONEY
from app.salary_words import CURRENCY, UNIT, parse_amount
from app.sentences import Sentence, split_sentences
from app.validator import format_rupees

SEVERITY_ORDER = {"info": 0, "warning": 1, "high": 2}


def pattern(text: str) -> re.Pattern[str]:
    """Compile a pattern that ignores case."""
    return re.compile(text, re.IGNORECASE)


# ---------- finding ----------


def find_clauses(doc: Document) -> list[ClauseHit]:
    """Collect every sentence that contains one of the clauses, with its numbers."""
    days_per_month = load_rules()["notice"]["days_per_month"]
    hits = []
    for sentence in split_sentences(doc.pages):
        found = (find_notice(sentence, days_per_month), find_bond(sentence, days_per_month), find_relocation(sentence))
        hits += [hit for hit in found if hit]
    return hits


# ---------- notice ----------

# "The notice period is ..."
NOTICE_PERIOD = pattern(r"\bnotice[- ]period\b|\bperiod of notice\b")
# The words that may stand just before a length: "[shall be not less than] 60 days"
AT_LEAST = r"(?:(?:of|at least|a|the|full|minimum|minimum of|not less than|period of|up to) )*"
IS = r"(?:is|are|be|being|remains?|stands at)"
# "60 days [prior written notice]", "one month's [notice]", "3 months [as notice period]"; not "after 6 months[, notice ...]"
BEFORE_NOTICE = pattern(r"^ ?(?:as (?:the |your |a )?)?(?:(?:of|prior|written|advance|advanced|minimum|in|clear),? )*notice\b(?! board)")
# "[notice of at least] 60 days", "[Notice period:] 2 months", "[notice of termination shall be] 90 days"
AFTER_NOTICE = pattern(
    r"(?<!take )(?<!takes )\bnotice(?: period)?(?: of (?:termination|resignation))?(?: in writing)? ?"
    rf"(?:[:=–-]|\(|as|for|(?:(?:will|shall|would|should|must) )?{IS})? ?{AT_LEAST}$"
)
# "[notice required from either side will be] 2 months"; a comma or "and" may start a new subject, so it is not allowed
NOTICE_IS = pattern(rf"\bnotice\b[^,;]*(?:,[^,;]*,[^,;]*)?(?:\b{IS}|:) {AT_LEAST}$")
# "[notice period after confirmation] 90 days", "[notice period increases from] 30 days"
NOTICE_PERIOD_THEN = pattern(rf"\bnotice period\b(?:(?!\b{IS}\b|\b(?:must|shall|will|may|can|has|have)\b)[^,;])*$")
# "[... must be served and settlement] will take 45 days": a verb followed by "and" means a second statement
SECOND_STATEMENT = pattern(rf"\b(?:{IS}|must|shall|will|may|can|has|have|applies)\b.* (?:and|but|while|whereas) ")
# "[within] 45 days", "[after the first] 6 months": when something happens, not how long the notice is
WHEN = pattern(
    r"\b(?:within|in|after|before|first|initial|last|every|each|completing|completed|completion of|(?:probation|training)(?: period)? of"
    r"|(?<!in )(?<!during )(?<!on )probation(?: period)? is|with more than|with over|exceeding|beyond|with|every|leave (?:for|of)|more than) (?:the |your |a |of )*$"
)
# "3 months [salary]", "6 months [of service]", "6 months [after joining]"
NOT_NOTICE_LENGTH = pattern(
    r"^ ?(?:of )?(?:(?:basic|gross|net|fixed|full|monthly|last|drawn) )*(?:basic|gross|salary|pay\b|wages|(?:\w+ )?service|probation|employment|leave|joining|experience"
    r"|(?:after|from|of) (?:your |the )?(?:date|joining))"
)
# A later length counts only if the words before it carry on about the notice.
NEXT_PART = pattern(r"[,;(]|\b(?:and|or|but|while|whereas)\b")
MAKES_IT = rf"(?:(?:will|shall|would|must) )?(?:{IS}|(?:be )?(?:increased?s?|extended|extends|reduced|reduces|extendable|rises|goes up|changes) to|becomes?)"
# "and [] 90 days after confirmation", "30 days [to] 90 days", "[it will be] 60 days", "[which increases to] 60 days"
SAME_NOTICE = pattern(rf"^ ?(?:then |thereafter )?(?:to |(?:(?:it|this|which|the same|(?:the |your )?notice(?: period)?) )?{MAKES_IT} )?{AT_LEAST}$")
# "[after confirmation] 60 days", "[once you are confirmed it will be] 60 days"; not "[after that your settlement will be] 45 days"
WHEN_PART = pattern(
    r"^ ?(?:during|after|post|upon|on|once|from|for|in|thereafter|then|if|when|where|until|following)\b"
    rf"(?:(?! {IS}\b| (?:will|shall|would|must|takes?|lasts?|continues?|runs?)\b) [\w()’'-]+)*"
    rf"(?: {IS} (?:confirmed|over|complete|completed|on probation)(?: it| this)?)?(?P<verb> {MAKES_IT})? {AT_LEAST}$"
)
# The word before the verb in such a part: "after [confirmation] it will be"
NOTICE_SUBJECT = pattern(r"\b(?:it|this|same|that|notice|notice period|confirmation|probation|confirmed|thereafter|then|employees|staff|others|year|over)$")
# "senior staff must [give] 90 days"
GIVES = pattern(r"\b(?:give|gives|giving|serve|serving) (?:us |the company )?(?:a )?$")
# After "and 90 days" the sentence must go on with "for managers", "after confirmation" or end; not "non-compete"
NOTICE_GOES_ON = pattern(
    r"^ ?(?:$|[.,;()/]|(?:for|during|after|post|if|once|on|upon|when|thereafter|then|subsequently|afterwards|otherwise|in|from|depending|based|as|at|by|or|and|notice|later)\b)"
)
# "During the notice period you may be placed on garden leave"
WHILE_ON_NOTICE = pattern(r"\b(?:during|throughout|while|serving|within|in) (?:on |serving )?(?:the |your |this |such )*notice\b")
# "No notice period applies", "without any notice"
NO_NOTICE = pattern(r"\bno notice\b|\bnotice period (?:is|will be|shall be) (?:not|nil|waived)\b")
# "resign", "either party": the sentence is about ending the job
ENDING_JOB = pattern(
    r"\b(?:terminat\w+|resign\w*|separat\w+|quit\w*|exit\w*|either (?:party|side)|leaving|leave (?:the|this|our|us)\b"
    r"|end (?:this|the|your)|relieved|relieving|in lieu|employment)"
)
# "7 days' notice of any meeting", "30 days notice for a holiday"
OTHER_NOTICE = pattern(
    r"\b(?:meetings?|polic(?:y|ies)|change|chang(?:es|ed|ing)|amend\w*|modif\w+|revis\w+|transfer\w*|relocat\w*|deput\w+|holiday|vacation"
    r"|leave|shift|roster|inspect\w+|audit\w*|visit|training|event|address|travel|benefit|benefits|interview|show cause|insurance)\b"
)
# "The company may change its policies ..."; not "terminate your employment under these terms"
CHANGING_RULES = pattern(
    r"\b(?:chang|amend|modif|revis|withdraw|updat|terminat|discontinu)\w*(?: (?!employment|services?\b|under|per\b)\w+){0,5} "
    r"(?:polic(?:y|ies)|benefits?|rules?|plans?|schemes?|terms|insurance|handbook)\b"
)


def find_notice(sentence: Sentence, days_per_month: int) -> ClauseHit | None:
    """Find a sentence about the notice for ending the job, with its longest notice."""
    text = sentence.text
    has_phrase = NOTICE_PERIOD.search(text)
    if not re.search(r"\bnotice\b", text, re.IGNORECASE) or CHANGING_RULES.search(text):
        return None
    if not has_phrase and OTHER_NOTICE.search(text) and not ENDING_JOB.search(text):
        return None

    lengths = notice_lengths(text)
    if not lengths and (not has_phrase or NO_NOTICE.search(text)):
        return None
    days = max((length.days(days_per_month) for length in lengths), default=None)
    return ClauseHit(type="notice", quote=text, page=sentence.page, days=days)


def notice_lengths(text: str) -> list[Duration]:
    """Pick the lengths that belong to the word "notice", and later ones that clearly carry on from them."""
    accepted: list[Duration] = []
    only_attached = WHILE_ON_NOTICE.search(text) is not None
    carries_on, previous_end = False, 0
    for duration in find_durations(text):
        between = text[previous_end:duration.start]
        is_time_of_event = WHEN.search(near_before(text, duration)) or NOT_NOTICE_LENGTH.search(near_after(text, duration))
        if is_attached(text, duration):
            accepted.append(duration)
            carries_on = True
        elif is_time_of_event:
            continue  # "after 6 months": skip it, and keep looking from the last length
        elif not only_attached and not accepted and is_first_length(text[:duration.start]):
            accepted.append(duration)
            carries_on = True
        elif not only_attached and carries_on and continues_notice(between, near_after(text, duration)):
            accepted.append(duration)
        else:
            carries_on = False  # the sentence has moved on to another subject
        previous_end = duration.end
    return accepted


def is_attached(text: str, duration: Duration) -> bool:
    """Spot "90 days notice" and "notice period of 90 days"."""
    return bool(BEFORE_NOTICE.search(near_after(text, duration)) or AFTER_NOTICE.search(near_before(text, duration)))


def is_first_length(before: str) -> bool:
    """Spot "notice required from either side will be 2 months", where other words stand in between."""
    before = before[-200:]
    notice = re.search(r"\bnotice\b", before, re.IGNORECASE)
    if not notice or SECOND_STATEMENT.search(before[notice.start():]):
        return False
    return bool(NOTICE_IS.search(before) or NOTICE_PERIOD_THEN.search(before))


def continues_notice(between: str, after: str) -> bool:
    """Spot "[30 days during probation] and 90 days after confirmation", but not "and your probation will be 6 months"."""
    part = NEXT_PART.split(between[-200:])[-1]
    if GIVES.search(part):
        return True
    if not part.strip():
        return NOTICE_GOES_ON.search(after) is not None
    if SAME_NOTICE.search(part):
        return True
    when = WHEN_PART.search(part)
    if not when:
        return False
    return when["verb"] is None or NOTICE_SUBJECT.search(part[:when.start("verb")].rstrip()) is not None


def near_before(text: str, duration: Duration) -> str:
    """Give the words just before a duration."""
    return text[max(0, duration.start - 80):duration.start]


def near_after(text: str, duration: Duration) -> str:
    """Give the words just after a duration."""
    return text[duration.end:duration.end + 80]


# ---------- bond ----------

# "service bond", "sign a bond", "bond period", "bond of 2 years", "two-year bond"; not "bond with your team"
BOND = pattern(
    r"\b(?:service|employment|training|surety|indemnity|retention)[- ]bond\b"
    r"|\b(?:sign|execute|furnish|submit|enter into|under|breach(?:es|ing)?(?: of)?|complet(?:e|ing)|break(?:ing)?) (?:a|an|the|any|this)(?: \w+)? bond\b(?! (?:with|between))"
    r"|\bbond (?:period|amount|agreement|clause|value)\b|\bbond (?:of|for) (?:a period of )?(?:rs|inr|₹|[0-9]|one|two|three|\w+ \()"
    r"|\bbond ?[:=]|\b(?:years?|months?)[’']?s?[- ](?:service |employment |training )?bond\b"
)
# "sign a service agreement for 24 months"
SERVICE_AGREEMENT = pattern(r"\b(?:service|training|retention) agreement\b")
AGREEMENT_BINDS = pattern(r"\b(?:sign|execute|enter into|minimum|leave|resign|months?|years?)\b")
# "minimum service period", "lock-in period", "committed tenure"
MINIMUM_SERVICE = pattern(
    r"\b(?:minimum|mandatory|compulsory|committed) (?:\w+ ){0,2}(?:service|tenure|employment|stay)\b|\block[- ]in period\b"
    r"|\bservice commitment\b"
)
# "serve", "remain with", "continue working"; not "remain confidential" or "continue to receive"
STAY = (
    r"(?:serve|work (?:with|for|at)|stay (?:with|at|in|for)|(?:remain|continue) (?:with|in|employed|working|to work|for)"
    r"|(?:continue|commit to) your (?:service|employment)|committed to)"
)
# "[serve the company for at least] 2 years", "[work with us for a minimum period of] 18 months"
MUST_STAY = pattern(rf"\b{STAY}\b[^.;]{{0,60}}\b(?:minimum|at least|not less than)(?: \w+){{0,3}} $")
# "[bound to serve the company for] two years"
BOUND_TO_STAY = pattern(
    rf"\b(?:bound to|required to|obliged to|agree to|undertake to|must|shall) {STAY}\b[^.;]{{0,60}}"
    r"\bfor (?:a |the )?(?:full )?(?:period of )?$"
)
# "[you shall not resign for a period of] 24 months", "[you cannot leave before completing] 2 years"
MAY_NOT_LEAVE = pattern(
    r"\b(?:not|cannot) (?:be (?:allowed|permitted|able) to )?(?:resign|leave|quit)\b[^.;]{0,60}"
    r"\b(?:for|before|within|until|during)\b[^.;]{0,30}$"
)
# "you must complete at least 24 months of service"
COMPLETE_SERVICE = pattern(
    r"\b(?:must|shall|required to|need to|have to|agree to) complete\b[^.;]{0,60}"
    r"\b(?:years?|months?) (?:of )?(?:continuous )?(?:service|employment)\b"
)
# "the bonus is paid if you remain with us for at least 12 months": a reward, not a duty
IF_YOU_STAY = pattern(rf"\b(?:if|when|once|after|provided) (?:that )?you (?:\w+ )?{STAY}\b")
# "5 years of service [to be eligible for gratuity]", "minimum notice period", "2 years of experience"
NOT_A_BOND = pattern(r"\b(?:gratuity|eligib\w+|entitled|experience|probation\w*|notice|vest\w*|hours|leave encashment|holidays?)\b")

# What has to be paid back: "training costs", "joining bonus"; not "training material"
PAID_BACK = pattern(
    r"\b(?:training(?! (?:materials?|manuals?|certificates?|documents?|kit))|joining bonus|sign[- ]?on bonus|signing bonus|retention bonus|certification|onboarding"
    r"|(?:relocation|joining|hiring|recruitment|visa)(?: \w+){0,3} (?:cost|costs|expenses|allowance|amount|assistance|bonus|support))\b"
)
DAMAGES = pattern(r"(?<!no )(?<!without )(?<!without any )\bliquidated damages\b")
# "a penalty of Rs. 50,000"; not "without penalty"
PENALTY = pattern(r"(?<!no )(?<!without )(?<!without any )\bpenalty\b")
# "you must repay", "will be recovered", "clawback"
PAYS_BACK = pattern(
    r"\b(?:repay\w*|repaid|pay(?:ing)? back|paid back|refund\w*|recover\w*|claw(?:ed)?[- ]?back|deduct\w*"
    r"|reimburse (?:to )?(?:the company|us|the employer)|reimbursed (?:to (?:the company|us)|by (?:you|the employee)))\b"
    r"|\b(?:you|employee)(?: (?!company|employer|we\b)\w+){1,6} (?:reimburse|pay)\b"
    r"|\b(?:payable|borne|paid)(?: \w+){0,4} by (?:you|the employee)\b|\b(?:you|employee)(?: \w+){1,3} liable for\b"
)
# "return the joining bonus", "give back the bonus", "the bonus must be returned"; not "return your laptop"
MONEY_WORD = r"(?:bonus|costs?|expenses?|fees?|allowance|amount|sum|money)"
RETURNS_MONEY = pattern(
    rf"\b(?:return|give back)(?: \w+){{0,4}} {MONEY_WORD}\b|\bgive(?: \w+){{0,4}} {MONEY_WORD} back\b"
    rf"|\b{MONEY_WORD}(?: \w+){{0,4}} (?:be|is|are) (?:returned|given back)\b"
)
# "the company will reimburse", "we will refund": money that goes to the employee
COMPANY_PAYS = pattern(
    r"\b(?:company|we|employer)(?: (?:will|shall|may|can|also|agrees?|to|fully|would|undertakes)){0,4} "
    r"(?:reimburse|refund|repay|return|pay|bear|cover|sponsor)\b"
    r"|\b(?:reimbursed|refunded|repaid|returned|paid) (?:to you|by the company|by us)\b|\byou will be (?:reimbursed|refunded|paid)\b"
)
# "if you leave", "before completing", "resign within"
LEAVING = pattern(
    r"\b(?:leave|leaves|leaving|left|resign\w*|quit\w*|exit\w*|separat\w+|terminat\w+|cease\w*|discontinu\w+"
    r"|(?:before|prior to|without|not|fail to|failing to) complet\w+"
    r"|(?:employment|services?|contract)(?: \w+){0,3} (?:ends?|ended|comes? to an end))\b"
)
BOND_NAME = (
    r"(?:bond|service agreement|training agreement|service period|lock[- ]in|minimum service|minimum period|service commitment)"
)
# "without completing the bond", "no employee who leaves during the bond": here a bond does exist
BREAKING_IT = r"(?!(?:\w+ ){0,3}(?:complet|finish|honou?r|fulfil|serving|leav|resign))"
# "There is no service bond", "not required to sign any bond", "Service bond: NA"
NO_BOND = pattern(
    rf"\b(?:no|without|free (?:of|from)) {BREAKING_IT}(?:\w+ ){{0,3}}{BOND_NAME}\b"
    r"|(?:\b(?:not|never|nor)|n['’]t)(?: \w+){0,3} "
    r"(?:require\w*|ask\w*|need\w*|have|include\w*|contain\w*|impose\w*|carry|involve|subject|bound|any)"
    rf"(?: \w+){{0,5}} {BOND_NAME}\b"
    rf"|\bnot an? (?:\w+ )?{BOND_NAME}\b|\bnot (?:be )?(?:bound|required|obliged) to {STAY}\b"
    r"|\bbond\b(?: \w+){0,3} (?:not applicable|not required|not be required|waived)\b|\bbond ?[:=–-]? ?(?:na|n/a|n\.a|nil|none|no|not (?:applicable|required))\b"
)
# "you will not have to repay", "not recoverable"; but "if you do not stay 12 months you must repay" is a repayment
REPAID = r"(?:repay|refund(?:ed)?|return|recover(?:ed|able)?|reimburse|pay back|give back|deduct(?:ed)?)"
NO_REPAYMENT = pattern(
    rf"\b(?:not|never)(?: (?:be|have|need|required|obliged|asked|liable|to|seek)){{0,4}} {REPAID}\b"
    rf"|\bneither\b(?: \w+){{0,12}} {REPAID}\b"
    rf"|\bno (?:repayment|recovery|refund)\b|\bno (?:part|portion|amount)\b(?: \w+){{0,6}} {REPAID}\b"
)
# "3 months [notice]", "2 months [salary]", "5 years [of experience]"
NOT_BOND_LENGTH = pattern(r"^ ?(?:of )?(?:prior |written |advance )*(?:notice|salary|basic|gross|pay\b|probation|experience)")
# "[repay the bonus within] 6 months": the time to pay, not the time to stay
TIME_TO_PAY = pattern(
    r"\b(?:repay|repaid|refund|refunded|recovered|paid back|pay back)\b"
    r"(?: (?!if|when|on|upon|should|leaving|unless|in|where|before)\w+){0,8} (?:within|over|in) $"
)
PROBATION_BEFORE = pattern(r"\bprobation(?: period)? (?:of|is|for) $")
NOT_BOND_AMOUNT = pattern(r"\b(?:ctc|salary|stipend|cost to company)\b[^,;]{0,25}$")
# "Rs. 200 [a month]": how often, not how long
RATE = re.compile(r"(?:[0-9]|/-|only) $")
# These are taken from every salary, whether or not the employee leaves
USUAL_DEDUCTION = pattern(r"\b(?:professional tax|income tax|tax|tds|provident fund|pf|esi|insurance|premium|canteen|transport)\b")
SHORTEST_BOND_DAYS = 90  # fewer days, as in "repay within 30 days", is a payment date


def find_bond(sentence: Sentence, days_per_month: int) -> ClauseHit | None:
    """Find a sentence that ties the employee to the company for some time, or makes leaving cost money."""
    text = sentence.text
    if not (has_repayment(text) or has_commitment(text)):
        return None
    months = [
        d.months(days_per_month) for d in lengths_of_time(text)
        if (d.unit in ("month", "year") or d.days(days_per_month) >= SHORTEST_BOND_DAYS)
        and not NOT_BOND_LENGTH.search(near_after(text, d)) and not PROBATION_BEFORE.search(near_before(text, d))
        and not TIME_TO_PAY.search(near_before(text, d))
    ]
    return ClauseHit(
        type="bond", quote=text, page=sentence.page, months=max(months, default=None), amount=bond_amount(text)
    )


def lengths_of_time(text: str) -> list[Duration]:
    """List the durations, leaving out rates such as "Rs. 200 a month"."""
    return [d for d in find_durations(text) if not (text[d.start:d.start + 2].lower() == "a " and RATE.search(near_before(text, d)))]


def has_commitment(text: str) -> bool:
    """Spot a bond, a service agreement or a minimum time to stay."""
    if NO_BOND.search(text):
        return False
    if BOND.search(text) or (SERVICE_AGREEMENT.search(text) and AGREEMENT_BINDS.search(text)):
        return True
    if NOT_A_BOND.search(text):
        return False
    if MINIMUM_SERVICE.search(text) or COMPLETE_SERVICE.search(text):
        return True
    if IF_YOU_STAY.search(text):
        return False
    before_durations = [near_before(text, d) for d in find_durations(text) if d.unit in ("month", "year")]
    return any(p.search(before) for p in (MUST_STAY, BOUND_TO_STAY, MAY_NOT_LEAVE) for before in before_durations)


def has_repayment(text: str) -> bool:
    """Spot money the employee must pay back, but not money the company pays to the employee."""
    if DAMAGES.search(text):
        return bool(LEAVING.search(text) or (re.search(rf"\b{BOND_NAME}\b", text, re.IGNORECASE) and not NO_BOND.search(text)))
    # Cut out what is not repaid and what the company pays, then see if anything is left for the employee to pay.
    # "Nothing is recovered unless you resign within a year" does mean that money is recovered.
    left = text if re.search(r"\bunless\b", text, re.IGNORECASE) else NO_REPAYMENT.sub(" ", text)
    left = COMPANY_PAYS.sub(" ", left)
    if has_exit_cost(text, left):
        return True
    if not PAID_BACK.search(text) or not (PAYS_BACK.search(left) or RETURNS_MONEY.search(left)):
        return False
    you_repay = re.search(r"\b(?:you|employee)\b(?: \w+){1,6} (?:repay|refund|pay back|reimburse)\b", left, re.IGNORECASE)
    return bool(you_repay or LEAVING.search(text))


def has_exit_cost(text: str, left: str) -> bool:
    """Spot "if you exit before two years, Rs. 1,50,000 will be recovered", which does not say what the money is for."""
    if not LEAVING.search(text) or re.search(r"\bnotice\b", text, re.IGNORECASE) or USUAL_DEDUCTION.search(text):
        return False
    has_time = any(d.unit in ("month", "year") for d in lengths_of_time(text))
    return has_time and bond_amount(text) is not None and bool(PENALTY.search(left) or PAYS_BACK.search(left))


def bond_amount(text: str) -> int | None:
    """Find the largest amount of money in the sentence, leaving out the salary itself."""
    amounts = []
    for money in MONEY.finditer(text):
        is_money = re.search(rf"{CURRENCY}|(?:{UNIT})$", money.group(), re.IGNORECASE) or text[money.end():].startswith("/-")
        if is_money and not NOT_BOND_AMOUNT.search(text[max(0, money.start() - 60):money.start()]):
            amounts.append(parse_amount(money.group()))
    return max((amount for amount in amounts if amount), default=None)


# ---------- relocation ----------

# "transferred", "to relocate", "deputed"
MOVE = pattern(r"\b(?:transfer(?:red)?|relocated?|post(?:ed)?|deputed?|seconded|reassign(?:ed)?|assign(?:ed)?|moved?|shift(?:ed)?)\b")
# These verbs have many other uses, so they need "any" or "another" place after them.
WEAK_MOVE = pattern(r"assign|reassign|mov|shift")
# "assigned [additional duties in any team]"
GIVEN_WORK = pattern(r"^ (?:\w+ ){0,3}(?:duties|tasks?|work|responsibilit\w+|roles?|projects?(?! or\b|,))\b")
# "any [location]", "another [office]", "elsewhere"
OTHER_PLACE = pattern(
    r"\b(?:any|another|other|different|various)\b(?: [\w,/-]+){0,6} "
    r"(?:locations?|offices?|branch(?:es)?|departments?|cit(?:y|ies)|places?|sites?|units?|divisions?|states?|countr(?:y|ies)"
    r"|facilit(?:y|ies)|establishments?|compan(?:y|ies)|entit(?:y|ies)|subsidiar(?:y|ies)|affiliates?|teams?|premises"
    r"|parts?|areas?|regions?|zones?|projects?|clients?|customers?|groups?|functions?|verticals?)\b"
    r"|\banother\b|\banywhere\b|\belsewhere\b|\b(?:any|other) of (?:its|our|the)\b"
)
# "the Pune [office]", or "to Pune", "from Pune to Mumbai"
SOME_PLACE = pattern(
    r"\b(?:location|office|branch|department|city|site|unit|division|group compan(?:y|ies)|subsidiary)s?\b"
    r"|\b(?:within|across|to) (?:the |our |its )?(?:\w+ )?(?:group|company|organi[sz]ation)\b"  # "within the group"
)
TO_A_CITY = re.compile(r"^ (?:permanently |temporarily )?(?:from [A-Z][a-z]+ )?to [A-Z][a-z]+")
# Who or what is moved: the nearest of these before the verb decides. "you", but not "your salary"
PERSON = r"you|your (?:services?|employment|job|position|role|posting)|(?:the |an |any )?employees?"
THING = (
    r"(?:salary|salaries|pay|amounts?|money|funds?|balance|bonus|leaves?|provident fund|pf|gratuity|data|files?|information|documents?"
    r"|shares?|rights?|ownership|property|title|account|dues|settlement|calls?|vacanc\w+|openings?|policies)"
)
SUBJECT = pattern(rf"\b(?:(?P<person>{PERSON})|(?P<thing>{THING}))\b")
# "may", "can", "reserves the right to": it could happen later
MAY = pattern(r"\b(?:may|might|can|could|liable|right to|rights to|required to|subject to|discretion|agree to|willing to|prepared to)\b")
# "you may be required to transfer", "services are liable to transfer"
TOLD_TO = pattern(r"\b(?:required|asked|expected|directed|liable|subject) to\b")
WILL = pattern(r"\b(?:will|shall|must|should)\b")
# "you may request to be transferred", "will not be transferred"
BY_CHOICE = pattern(r"\b(?:request\w*|apply|applying|choose|wish|opt|prefer|ask|seek|not|never|cannot|no)\b")
# "Your services are transferable", "This is a transferable position"
TRANSFERABLE = pattern(r"(?<!non-)(?<!non )(?<!not )\btransferr?able\b")
JOB = pattern(r"\b(?:you|services?|employment|job|position|role|posting)\b")
# "Your place of work may change", "work location is subject to change"
PLACE_MAY_CHANGE = pattern(
    r"\b(?:(?:place|location) of (?:work|posting|employment)|(?:work|job|base|reporting|office|posting) location|workplace)\b"
    r"(?: \w+){0,4} "
    r"(?:may|can|subject to|could)\b(?: \w+){0,3} chang\w+"
)
# "your deployment will be at one of the following cities"
ONE_OF_PLACES = pattern(
    r"\b(?:deploy(?:ed|ment)|post(?:ed|ing)|plac(?:ed|ement)|based|work)\b(?: \w+){0,4} (?:one|any) of "
    r"(?:the following|the|our|these)(?: \w+){0,2} (?:cities|locations|offices|branches)\b"
)
# "you may be required to work from any of our offices"
WORK_ANYWHERE = pattern(r"\b(?:may|can|could) be (?:required|asked|expected|directed) to (?:work|travel and work|serve) (?:at|from|in|out of)\b")


# "the company may order [your transfer to] other branches"
YOUR_TRANSFER = pattern(r"\byour (?:transfer|relocation|deputation|secondment|re-?posting)(?= (?:to|from|within|across|between|anywhere)\b)")
# "the company may pay for your relocation to another city"
HELP_WITH_MOVE = pattern(r"\b(?:pay|paid|reimburse\w*|cover\w*|bear|cost|costs|expenses?|assist\w*|support\w*|help|request\w*|not)\b")


def find_relocation(sentence: Sentence) -> ClauseHit | None:
    """Find a sentence that lets the company move the employee to another place or department."""
    text = sentence.text
    can_move = any(is_employee_moved(text, verb) for verb in MOVE.finditer(text)) or is_your_transfer(text)
    is_transferable = TRANSFERABLE.search(text) and JOB.search(text)
    anywhere = WORK_ANYWHERE.search(text)
    works_anywhere = anywhere and OTHER_PLACE.search(text[anywhere.end():anywhere.end() + 100])
    if can_move or is_transferable or works_anywhere or PLACE_MAY_CHANGE.search(text) or ONE_OF_PLACES.search(text):
        return ClauseHit(type="relocation", quote=text, page=sentence.page)
    return None


def is_employee_moved(text: str, verb: re.Match[str]) -> bool:
    """Check one verb: who is moved, whether it is up to the company, and where to."""
    before, after = text[max(0, verb.start() - 120):verb.start()], text[verb.end():verb.end() + 150]
    person_after = re.match(rf" (?:{PERSON})\b", after, re.IGNORECASE)  # "transfer you", "transfer your services"
    subjects = list(SUBJECT.finditer(before))
    is_person = person_after or (subjects and subjects[-1]["person"])
    if not is_person:
        return False

    clause = before if person_after else before[subjects[-1].end():]
    # "You may transfer unused leave": here the employee moves something, and nobody moves the employee.
    is_active = verb.group().lower() in ("transfer", "post", "depute", "assign", "reassign", "move", "shift")
    if is_active and not person_after and not TOLD_TO.search(clause):
        return False
    if verb.group().lower() == "relocate" and re.search(r"\b(?:may|can|could|might) $", clause, re.IGNORECASE) and not person_after:
        return False  # "you can relocate to any city you like"
    if WEAK_MOVE.match(verb.group()) and GIVEN_WORK.search(after):
        return False
    if BY_CHOICE.search(clause[-60:]) or re.match(r" (?:\w+ ){0,2}for (?:a |the )?training\b", after, re.IGNORECASE):
        return False
    if person_after:
        after = after[person_after.end():]
    other_place = OTHER_PLACE.search(after)
    if MAY.search(clause) and not WEAK_MOVE.match(verb.group()):
        return bool(other_place or SOME_PLACE.search(after) or TO_A_CITY.match(after))
    return bool(other_place and (MAY.search(clause) or WILL.search(clause)))


def is_your_transfer(text: str) -> bool:
    """Spot "the company may order your transfer to other branches"."""
    move = YOUR_TRANSFER.search(text)
    if not move or not MAY.search(text) or HELP_WITH_MOVE.search(text):
        return False
    after = text[move.end():move.end() + 150]
    return bool(OTHER_PLACE.search(after) or SOME_PLACE.search(after) or TO_A_CITY.match(after))


# ---------- judging ----------


def clause_flags(hits: list[ClauseHit], type: str, rules: dict) -> list[Flag]:
    """Give at most one flag for a type of clause: the longest notice, or the most severe of the others."""
    judges = {"notice": judge_notice, "bond": judge_bond, "relocation": judge_relocation}
    hits = [hit for hit in hits if hit.type == type]
    if not hits:
        return []
    if type == "notice":
        hits = [max(hits, key=lambda hit: -1 if hit.days is None else hit.days)]
    flags = [judges[type](hit, rules) for hit in hits]
    return [max(flags, key=lambda flag: SEVERITY_ORDER[flag.severity])]  # max keeps the first one on ties


def make_flag(hit: ClauseHit, severity: str, message: str) -> Flag:
    """Build a flag that quotes the letter."""
    return Flag(type=hit.type, severity=severity, message=message, quote=hit.quote, page=hit.page)


def judge_notice(hit: ClauseHit, rules: dict) -> Flag:
    """Longer notice makes it harder to change jobs."""
    if hit.days is None:
        return make_flag(hit, "info", "The letter mentions a notice period but not how long it is. Ask HR.")
    if hit.days > rules["notice"]["high_above_days"]:
        return make_flag(hit, "high", f"The notice period is {hit.days} days, which is very long. Ask if it can be reduced.")
    if hit.days > rules["notice"]["warning_above_days"]:
        return make_flag(hit, "warning", f"The notice period is {hit.days} days. Many new employers will not wait this long.")
    return make_flag(hit, "info", f"The notice period is {hit.days} days.")


def judge_bond(hit: ClauseHit, rules: dict) -> Flag:
    """A long bond, or one with an amount, can cost real money."""
    details = []
    if hit.months:
        details.append("1 month" if hit.months == 1 else f"{hit.months} months")
    if hit.amount:
        details.append(f"an amount of {format_rupees(hit.amount)}")
    message = "Leaving early may cost you money, or you may have to stay for a minimum time"
    message += f" (the letter mentions {' and '.join(details)})." if details else "."
    is_long = hit.months is not None and hit.months > rules["bond"]["high_above_months"]
    return make_flag(hit, "high" if is_long or hit.amount else "warning", message)


def judge_relocation(hit: ClauseHit, rules: dict) -> Flag:
    """Moving to another city or team is worth asking about before joining."""
    return make_flag(hit, "warning", "The company can move you to another place or team. Ask how likely this is.")


def variable_flag(salary: ParsedSalary, rules: dict) -> list[Flag]:
    """Warn when a large part of the CTC is not guaranteed."""
    if not salary.ctc or salary.variable <= 0:
        return []
    share = salary.variable * 100  # compared with percent x ctc, so there is no rounding
    severity = "info"
    if share > rules["variable"]["high_above_percent"] * salary.ctc:
        severity = "high"
    elif share > rules["variable"]["warning_above_percent"] * salary.ctc:
        severity = "warning"
    percent = f"{share / salary.ctc:.1f}".removesuffix(".0")
    message = f"Variable pay is about {percent}% of your CTC. It is not guaranteed and is not in the monthly figure."
    return [Flag(type="variable", severity=severity, message=message, quote="", page=None)]
