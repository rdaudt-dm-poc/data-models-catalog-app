# Data classification from a catalog: design (POC)

Date: 2026-12-28. Status: draft, awaiting approval.

## Intent

Today classification is a field in each model file, checked by a list of column
names (rule C-01). A pull request can relabel a column, the list misses names such
as `HomeAddress`, and every extracted column is `unclassified`.

Instead, a data catalog owns classification, following the organization's policy
and the data architects' (DA) judgement. This solution reads it and makes the DA
aware of personal and sensitive data in a proposed change. For the POC the catalog
is a file: table and column metadata dumped once from the SQL Server data
dictionary, then tagged by a script. It stands in for a real catalog such as
OpenMetadata.

## Goals

- Model files hold no classification.
- A pull request shows what the catalog says about the columns it touches.
- New columns, which the catalog does not know, get a predicted classification.
- The DA sees the result before deciding.

## Non-goals

- Blocking a change on privacy grounds. Findings are warnings.
- Classifying as part of a model change. Tags are kept with the catalog, not the models.
- A connection to OpenMetadata or another catalog server.
- Profiling data values. Only names, types and descriptions are read.
- Hiding classification in a public repository (acceptable for this POC only).
- AI auto-approval (parked).

## Approaches

| Approach | Trade-off |
|---|---|
| Labels in model files, better name list | Simple, but the author of a change can edit the label |
| Live OpenMetadata API from CI | Current, but needs the instance exposed or a hosted one that sleeps |
| Self-hosted runner beside OpenMetadata | Private, but risky on a public repository |
| One-time OpenMetadata export to a file | Has glossary and owners, but needs a running, ingested instance and a new client |
| **One-time SQL Server export to a file, with in-memory similarity search (chosen)** | Reuses the extractor's queries; no server or token; no glossary or owners, and can be out of date |

## Design

### The fake catalog

Three files in `catalog/` in the models repository:

| File | Holds | Written by |
|---|---|---|
| `export.json` | Metadata from the SQL Server data dictionary, without classification | `tools/catalog_export.py` |
| `overrides.yaml` | DA decisions: full column name, level, category, reason | A DA |
| `columns.json` | The export with tags added; what the checks read | `tools/catalog_tag.py` |

1. **Export**, run by hand by a DA with a Windows login to SQL Server. It reuses
   the extractor's read-only queries (`tools/extract/catalog.py`) on
   `AdventureWorks2019` and `AdventureWorksDW2019`: export date and, per column,
   full name (service, database, schema, table, column), type, nullability and
   `MS_Description`. The service name is the one the models use.
2. **Tag**, run after an export or a change to the overrides or patterns. For each
   column it applies the first of: a DA override; a matching policy pattern; the
   default, Internal with no category. Each column records which of the three
   decided it. The script needs no database.
3. **Publish**: a pull request a DA approves. `columns.json` is never edited by
   hand; a DA override goes into `overrides.yaml`, then the script is run again.

Checks read `columns.json` from `main`, never from the pull request.

### Catalog module

`tools/catalog.py`, the only thing that knows where metadata comes from:

- `lookup(full_name)`: exact match.
- `neighbours(column)`: the 10 most similar catalogued columns, by local
  embeddings of table name, column name, type and description, using the model
  already pinned in `tools/similar.py`.

### On a pull request

| Column in the change | Source | Shown as |
|---|---|---|
| Tagged by a DA or a pattern | `lookup` | **Catalog says** |
| Tagged by default | `lookup` | **No pattern matched**: not reviewed by a DA |
| Not in the catalog, though not new | `lookup` | **Not assessed** |
| Renamed | `lookup` of the old name | **Catalog says (old name)**: reapply after deployment |
| New | name patterns, then `neighbours` and the AI | **Predicted** |
| Dropped | `lookup` | **Catalog says** |

- The AI gets the policy, the new columns and their neighbours. It must answer for
  every new column: category or none, policy clause, reason.
- A name that matches a policy pattern is flagged even if the AI says none. Both
  are shown.
- A missing catalog, a failed search or a missing answer shows **Not assessed**,
  never "no personal data".
- If the AI review does not run, the lookups and name matches are still shown.
- Privacy results never change the `ai-review` verdict, its conclusion or its
  failure count.

### Making the DA aware

- A **Privacy** section at the top of the AI review comment: column, source,
  level, category, reason, and the export date.
- Label `privacy:review` when a column is personal or restricted data, or not
  assessed.
- The `ai-review` check title, and so the Telegram message, states the count.
- The decision log records the flags the DA was shown.

### Removing classification from the models

The schema requires the field and `model-schema` has no bypass, so this is staged:

1. App release: the field is optional; rule C-01 is removed; the extractor, ERD
   editor and assistant skills stop writing it. Move `app.pin`.
2. Models pull request: delete the field from every file. The AI review may find
   it too large, so a DA may need the bypass with a decision.
3. App release: the schema rejects the field. Move `app.pin`.

### What changes where

| Repository | Changes |
|---|---|
| App | `tools/catalog.py`, `tools/catalog_export.py`, `tools/catalog_tag.py`, `review.py`, `decisions.py`, `standards/` (policy, C-01 out), schema, extractor, ERD editor, skills, docs, tests |
| Models | `catalog/` (three files); workflows for the label and message; `app.pin` |

The policy lives at `standards/data-classification-policy.md` (appendix below), so
a change to it reaches the checks only when a DA approves an `app.pin` move. Its
name patterns are kept in a companion YAML file that the code reads. Patterns can
be limited to a table or schema, so that `Product.Name` is not treated as a
person's name.

## Calls I made (please check)

1. **Name patterns stay, as one more warning source**, as you first proposed.
2. **DA overrides live in a separate file**, so a new export or tagging run does
   not lose them.
3. **An unmatched column is Internal by default**, shown as "no pattern matched"
   and not labelled for review.
4. **Person keys** such as `BusinessEntityID` are not flagged, to avoid noise.

## Risks and unverified

- The catalog knows only what SQL Server holds: a column without an
  `MS_Description` is matched on its names and type alone.
- The export goes stale until someone runs it again.
- Tags are only as good as the patterns and overrides. A column the patterns miss
  reads as Internal until a DA overrides it.
- A vaguely named and described new column can be predicted wrongly, and a
  warning can be overlooked.

---

## Appendix: Adventure Works Cycles Data Classification Policy (AW-DCP-01 v1.0)

*Made up for this POC. Not legal advice.*

### 1. Scope

Adventure Works Cycles makes bicycles and sells them to resellers and to
individual customers online, in North America, Europe and Australia. This policy
covers data about customers, prospective buyers, employees, job candidates, and
the contacts of resellers and vendors. It is written with GDPR, CCPA/CPRA, PIPEDA,
the Australian Privacy Act and PCI DSS in mind.

### 2. Levels

Every column has one level. Where two apply, the higher one wins.

| Level | Tag | Meaning | Examples |
|---|---|---|---|
| Public | `AWLevel.Public` | Published by the company | Product name, list price, product description |
| Internal | `AWLevel.Internal` | Ordinary business data | Order quantity, inventory, territory |
| Confidential | `AWLevel.Confidential` | Harmful to the business or a person if disclosed; includes ordinary personal data | Customer email, standard cost, vendor credit rating |
| Restricted | `AWLevel.Restricted` | Serious harm, or regulated | Card number, national ID, pay rate, password hash |

### 3. Personal data categories

A column holding personal data also has one category tag, `AWPersonal.<Category>`.

| Clause | Category | Level | What it covers | Typical columns |
|---|---|---|---|---|
| 3.1 | `Identity` | Confidential | A person's name | FirstName, MiddleName, LastName, FullName, ReviewerName, EmergencyContactName |
| 3.2 | `Contact` | Confidential | Reaching or locating a person | EmailAddress, Phone, PhoneNumber, TelephoneNumber, AddressLine1, AddressLine2, City with address, PostalCode, SpatialLocation, EmergencyContactPhone |
| 3.3 | `GovernmentID` | Restricted | Identifiers issued by a state | NationalIDNumber, TaxID, passport or licence numbers |
| 3.4 | `Credential` | Restricted | Signing in | LoginID, PasswordHash, PasswordSalt |
| 3.5 | `PaymentCard` | Restricted | PCI DSS data | CardNumber, ExpMonth, ExpYear, CreditCardApprovalCode |
| 3.6 | `Compensation` | Restricted | What an employee is paid | Rate, BaseRate, PayFrequency, Bonus, CommissionPct, individual SalesQuota |
| 3.7 | `Demographic` | Confidential | Traits and circumstances | BirthDate, Gender, MaritalStatus, YearlyIncome, TotalChildren, Education, Occupation, HouseOwnerFlag, NumberCarsOwned, CommuteDistance |
| 3.8 | `Health` | Restricted | Health or leave that reveals it | SickLeaveHours, medical or disability notes |
| 3.9 | `FreeText` | Confidential | Fields that can hold any of the above | Resume, AdditionalContactInfo, Demographics, Comments about or by a person, EmployeePhoto |
| 3.10 | `Online` | Confidential | Online identifiers | IP address, device or cookie ID, database user name |

### 4. Judgement rules

1. **Context decides.** `Name` in `Product` is not personal data; `Name` of a
   person is. A reseller's or vendor's company name or address is not personal
   data; the name, email or phone of its contact person is.
2. **Mixed tables count as personal.** `Person.Address` holds home and business
   addresses, so it is treated as personal.
3. **Keys and surrogate IDs** are Internal and carry no category.
4. **Views and warehouse copies** keep the classification of their source column.
5. **Derived values** keep the category when a person can still be singled out
   (age from birth date). Totals across many people do not.
6. **When unsure**, choose the higher level and say why.

### 5. Handling

| Level | Expectation |
|---|---|
| Restricted | Named access only; masked outside production; never in free text or logs |
| Confidential | Role-based access; masked in test data |
| Internal | Any employee |
| Public | No restriction |

Handling is information for the reviewer. This solution does not enforce it.

### 6. Ownership

Data architects correct tags in the catalog and approve changes to this policy. A
tag set by a data architect overrides an automated one.
