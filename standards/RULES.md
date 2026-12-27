# Data modeling standards (DM-STD-01 v1.0)

Generated from `rules.yaml` by `python -m tools.rules_md`. Do not edit by hand.

Checks report only violations that a pull request introduces.

| ID | Rule | Severity | Checked by | Platforms |
|---|---|---|---|---|
| N-01 | Table names are PascalCase singular nouns. | blocking | validator | all |
| N-02 | Column names are PascalCase, letters and digits only. | blocking | validator | all |
| N-03 | A table's single-column primary key is named &lt;TableName>ID; a Header suffix is dropped (SalesOrderHeader → SalesOrderID). | blocking | validator | all |
| N-04 | Foreign key columns match the referenced key's name, optionally with a role prefix. | blocking | validator and AI reviewer | all |
| N-05 | Abbreviations only from the approved list; no reserved words. | blocking | validator | all |
| N-06 | Logical names are business terms in Title Case, with no abbreviations. | advisory | AI reviewer | all |
| D-01 | Every object and attribute has a description. | blocking | validator | all |
| D-02 | A description says what a row or value means, not a restatement of the name. | advisory | AI reviewer | all |
| K-01 | Every table has a primary key. | blocking | validator | all |
| K-02 | Relationships declare cardinality; their columns exist with matching types. | blocking | validator | all |
| T-01 | No deprecated types (text, ntext, image). | blocking | validator | sqlserver |
| T-02 | Yes/no attributes use bit and end in Flag. | advisory | validator and AI reviewer | sqlserver |
| C-01 | Attributes holding personal information are classified pii. | blocking | validator and AI reviewer | all |
| I-01 | Breaking changes (drop, rename, type narrowing, nullability tightening) with downstream consumers carry a justification in the PR. | blocking | validator and AI reviewer | all |
| I-02 | Views that depend on a changed column are updated in the same PR, or listed as accepted breakage. | blocking | AI reviewer | all |
| M-01 | A new table does not repeat a concept another table of the same model already holds, unless the pull request justifies it on a line starting "Justification:" followed by the new table's name. | blocking | AI reviewer | all |
