# A-01.1 pre-draw safety clarification

The SHA-256 of the prior protocol is 3fd1fcffbbf333bc37242d2cfa9355e6b07148a01888f60c0c7120c2c6108486. Before drawing cases, review of scope_synthesis.finish (437–459) distinguishes nonselection from a final scope veto. A candidate with a nonempty reason against the same ID in both successful scope_revision and scope_appeal is a double veto. Do not expose it as an optional record. Record it separately. An isolated suggestion does not establish a veto. No regex or new clinical rules.

The broad pre-draw eligibility criterion and hash are unchanged. If all records are vetoed the case still counts; no replacement. In a no-op the two writer requests must be byte-identical. To prevent meaningless repeated inference, reuse the control's literal result in this case (record the reuse explicitly; no independent credit). If this changes timing or scheduling make it explicit before dispatch. No new question is authorized.
