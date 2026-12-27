(how-to-airbyte-manage-postgresql-connectors)=

# Manage PostgreSQL connectors

This guide describes how to let the Airbyte charm create Airbyte sources and destinations for existing PostgreSQL 16 databases from Juju relations, instead of creating them by hand in the UI.

## Prerequisites

- A running Airbyte deployment (see the {ref}`tutorial <tutorial-airbyte-index>`)
- One or more PostgreSQL applications that provide the `postgresql_client` interface, such as [postgresql-k8s](https://charmhub.io/postgresql-k8s) 16

## Configure the connectors

Describe the connectors in the `postgresql-source-config` and `postgresql-destination-config` options. Each is a YAML mapping from the name of a PostgreSQL application to the settings of its connectors:

```bash
juju config airbyte-k8s postgresql-source-config='
<SOURCE_APP>:
  database_prefix: sales*
  name: "sales-{database}"
  schemas: [public, sales]
'
juju config airbyte-k8s postgresql-destination-config='
<DESTINATION_APP>:
  database_prefix: warehouse*
  schema: staging
'
```

`database_prefix` must end with `*`. The charm creates one connector per database that matches it, including databases created after the relation. The option descriptions on the [Charmhub configuration page](https://charmhub.io/airbyte-k8s/configurations) list every field.

## Integrate with PostgreSQL

Relate each PostgreSQL application on the endpoint that matches its role:

```bash
juju integrate airbyte-k8s:postgresql-source <SOURCE_APP>:database
juju integrate airbyte-k8s:postgresql-destination <DESTINATION_APP>:database
```

## Verify

List the connectors the charm manages. Omit `type` to list both sources and destinations:

```bash
juju run airbyte-k8s/leader list-managed-connectors type=source
```

The action reads the details from Airbyte, so it fails if Airbyte is unreachable.

## Behaviour to know about

- Connectors connect to every PostgreSQL endpoint over multi-host JDBC, preferring a secondary for sources and the primary for destinations. Extra `jdbc_url_params` are appended but cannot override `targetServerType`.
- Sources use the read-only `charmed_read` role, so their user cannot create or modify tables. That role can read every database the PostgreSQL charm manages, not only those that match `database_prefix`.
- The leader unit applies credential rotation, endpoint changes, and TLS (`verify-ca` with the provided CA) automatically.
- The charm never deletes connectors. When a relation, a config entry, or a database goes away, its connectors stay in place and are logged as orphaned. Re-creating the relation adopts them again.
- The charm never modifies connectors you created manually.
