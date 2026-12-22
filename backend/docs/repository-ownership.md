# Repository ownership and legacy data

The ownership migration creates `repository_owners`, a per-user ownership relation
with foreign keys to `users` and the existing canonical `repositories` table. A
unique `(user_id, repository_id)` key allows each account to import the same
GitHub repository independently without duplicating its GitHub ID, pull requests,
issues, or analytics records. Repository access and analytics are scoped through
this relation.

The migration is additive and idempotent on PostgreSQL. Existing
repositories are not assigned to any account: they have no `repository_owners`
row and are therefore hidden from normal users. Their collection and analytics
records remain intact. Newly imported repositories gain an ownership row only
after an authenticated user completes the import.

## Handling existing local data

After applying the migration, inspect repositories that have no owner:

```sql
SELECT r.id, r.full_name
FROM repositories r
LEFT JOIN repository_owners ro ON ro.repository_id = r.id
WHERE ro.repository_id IS NULL
ORDER BY r.full_name;
```

Do not bulk-assign these records to the first account or to a guessed owner.
After verifying the intended account and repository, an administrator may
deliberately grant ownership by inserting the specific verified IDs:

```sql
INSERT INTO repository_owners (user_id, repository_id)
VALUES (<verified_user_id>, <verified_repository_id>)
ON CONFLICT (user_id, repository_id) DO NOTHING;
```

The insert syntax uses PostgreSQL's `ON CONFLICT` support. Replace the
`<...>` placeholders with numeric IDs (the angle-bracketed form is explanatory,
not literal SQL). Verify each grant using the account's normalized email and the
repository's full name before running it.
