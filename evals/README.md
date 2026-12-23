# base-harness-evals

AI-as-a-judge evals of the example workflow (`graphs/`). Each case of a suite asks the
workflow a question; a judge agent scores the report from 1 to 5 against the expected facts.

```
uv run harness-graphs create-sample-database sales.sqlite
uv run harness-evals run --suite evals/suites/sales_analysis.yaml \
    --provider-config graphs/configs/providers/anthropic.yaml \
    --database sales.sqlite --output eval_report.json
```

This calls the real model and costs money. The exit code is 0 when every case passed, 1 when
one failed and 2 when the suite could not finish.
