# Adventure Works Cycles Data Classification Policy (AW-DCP-01 v1.0)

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
