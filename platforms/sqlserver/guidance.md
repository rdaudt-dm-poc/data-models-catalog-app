# SQL Server

What the modeling assistant and the AI reviewer need to know about models on
SQL Server. The rules themselves are only in `standards/rules.yaml`: read them
there, never from this page.

## Where an object lives

- A model is one SQL Server database: `models/sqlserver/<Database>/`.
- SQL Server groups objects in schemas (`Sales`, `Person`, `HumanResources`, ...).
  The schema is a field, `physical.schema`, and the prefix of the file name; it is
  never a folder. The file of `Sales.Customer` is `Sales.Customer.yaml`, so
  `Sales.Address` and `Person.Address` are two files in the same model.
- `dbo` is the default schema. Objects created without a schema land there, so a
  new object should name the schema that fits its subject instead of falling back
  to `dbo`, unless its neighbours are in `dbo`.
- `physical` holds `service`, `database`, `schema` and `name`. The platform is the
  folder, not a field.
- Ids have one namespace part, the schema: `sqlserver.<prefix>.<schema>.<object>`,
  for example `sqlserver.aw2019.sales.sales_order_header`. The id is not derived
  from the physical names, so a renamed table keeps its id.

## Types

- Write types as SQL Server names them, in lower case, with length or precision
  in brackets: `int`, `bigint`, `smallint`, `tinyint`, `bit`, `decimal(19,4)`,
  `money`, `nvarchar(50)`, `nvarchar(max)`, `varchar(20)`, `nchar(3)`, `date`,
  `datetime`, `datetime2`, `uniqueidentifier`, `varbinary(max)`, `xml`.
- `nvarchar` holds Unicode text, `varchar` does not. Match the neighbouring
  columns of the same kind.
- `bit` is SQL Server's yes/no type: a flag column is a `bit`. How flags are
  named is set by the rules.
- Some types are deprecated by Microsoft (`text`, `ntext`, `image`); which ones the
  catalog refuses is in the rules.
- A relationship joins columns of the same type on both sides.

## Views

A view carries its `sql` as SQL Server writes it (`CREATE VIEW [Schema].[Name] AS ...`)
and lists in `depends_on` the ids of every object the SQL reads. Every object it
reads must be in the same model.
