# Third-party notices

## Microsoft VisEval

This repository evaluates against
[Microsoft VisEval](https://github.com/microsoft/VisEval), pinned at commit
`e31f904bce65b029d2b5fa0edb3be786a73a5452`.

The benchmark data, reference SQL/VQL, evaluator source and related materials remain
subject to the terms and attribution of the upstream VisEval repository.

The semantic adapter in this project:

- reuses VisEval `chart_check` and `data_check` without modification;
- replaces the upstream SVG deconstruction stage with Vega runtime
  `role=mark` datum extraction because the upstream deconstructor cannot parse
  Vega-Lite SVG output;
- reports ordering through a separate Vega visible-mark screen-order adapter.

The project does not claim that the custom ordering adapter is the official VisEval
ordering implementation.

