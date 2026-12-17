# Should Kestrel pay this invoice?

Stores received 45 units. The supplier billed for 45. The invoice price looks different from the purchase order. Before holding the payment, check what Procurement signed.

That is the point of sample UC1-S04. Agreement AGR-3107 took effect on 15 September 2026. It sets the price of IT-2017 at ₹627.89, exactly what appears on line two. The invoice clears for ₹63,222.75. A comparison against the original order alone would miss the agreement.

## Run it locally

Use Python 3.12. The application uses the standard library. The original AZ4C download includes a private activity token. Run the supplied setup check in that original folder. Git ignores both copies of candidate.json by design. For a clean GitHub clone, begin with the commands below. The invoice application and its tests do not use the recording token.

```sh
cd code
cp -n .env.example .env
```

Enter a free Groq key in the local .env file and keep the supplied base URL. To use Gemini instead, leave the Groq key blank and set the Gemini key. Keep the key out of Git and out of the demo.

```sh
export DATA_DIR=..
python3 -m app run --case ../samples/UC1-S04.json --out out/review.json
cat out/review.json
# Replay the walkthrough case with a new trace
python3 -m app run --case tests/cases/UC1-T04.json --out out/shortage.json
tail -1 ../mock_system/erp_payment_status.jsonl
python3 -m app eval --cases ../samples
python3 -m app eval --cases tests/cases
```

Set DATA_DIR to the absolute path of another copy of the pack to switch inputs. The output stays in this project. Follow the trace_id in a result to out/traces/<trace_id>.jsonl. It contains the plan, tool evidence references, specialist findings, model attempts and the final write event.

## How the reviewers work

The input carries an invoice ID. The local evidence tool queries a read-only SQLite database, checks the policy version, reads the order of precedence and looks for a signed price revision. It supplies structured data to the agents. Vendor correspondence cannot change payment terms. The models receive selected fields rather than unrestricted access to files or SQL.

The planner chooses the order of work from the invoice header. It must cover duplicate and vendor risk, receiving and GST. An existing purchase order also requires pricing. With an unknown order there is no contract price to compare, so the pricing reviewer stays out. Compare tests T08 and T01. The tax and vendor checks still run because an invoice may have several problems.

Each specialist returns flags and a short finding. Python independently checks the flags using exact decimal comparisons. The policy determines the main reason and keeps the others. Free text never authorizes a payment. A rejected plan or finding triggers another attempt. Three unsuccessful attempts stop that case before the ERP write. A missing receipt is a business hold. An unreadable database or a missing item tax rate is a processing failure.

[Agent and data flow](docs/flow.md)

## Models and operational limits

Groq GPT-OSS 120B plans the work. GPT-OSS 20B handles narrow checks to reduce the load on the planner. The alternate Gemini configuration uses Flash and Flash Lite. The transport reads the provider address and key from the environment. A run normally needs four or five requests. Free quotas may slow the evaluation. The trace records latency and available token counts. Authentication errors stop immediately. Transient failures and rate limits have bounded retries.

This is Part A. The mock ERP records recommendations. Every hold and escalation and every payment over ₹500,000 carries needs_human. Only holds create a draft in the local mock outbox. Nothing sends an email or moves money. A new run appends a new trace-linked status and replaces the hold draft for that invoice. The two writes are separate. A failure between them can leave a draft without an ERP entry.

The pack lacks an ingestion timestamp. Duplicate checking treats same-date and earlier records as already in the books. Policy version 4.2 is required. The numeric thresholds are implemented in Python. A policy change needs a code review.

## Evaluation

Ten additional cases cover all nine primary reasons, two clean payment sizes and a combined failure. A case earns one point only if the decision, accepted main reason, amount within tolerance, human flag, case ID and required citations all match. Model or tool failures earn zero. The evaluation writes tests/score.json. The score describes the cases run here. Hidden cases are unmeasured.

For an offline policy and persistence check run `python3 -m unittest discover -s tests`. These tests supply fixture model replies. They check all five supplied examples and ten additional cases, plus an interrupted run. They cannot measure model quality.

The final Groq evaluation on 15 December 2026 scored 10/10 on the additional cases. The first run scored 4/10. Invalid response shapes and rate limits prompted stricter JSON output, explicit plan validation and longer waits. The five supplied cases also passed the offline policy checks.
