-- Apply only to a dedicated, already provisioned non-owning role on schema 0009.
GRANT SELECT ON memberships,login_sessions,accounts,workspaces,oauth_grants,oauth_flows,
    workflow_jobs,deliveries,distribution_assets,operator_events,provider_capacity,rehearsal_handoffs
    TO clipper_distribution;
GRANT INSERT,UPDATE ON accounts,oauth_grants,oauth_flows,workflow_jobs,deliveries TO clipper_distribution;
GRANT UPDATE(stopped,updated_at) ON workspaces TO clipper_distribution;
GRANT UPDATE(revoked_at) ON distribution_assets TO clipper_distribution;
GRANT INSERT ON operator_events,workflow_events,workflow_outbox TO clipper_distribution;
GRANT SELECT(id) ON workflow_events TO clipper_distribution;

GRANT SELECT ON account_samples,account_revenue TO clipper_distribution;

GRANT SELECT,INSERT ON asset_folders,folder_assets TO clipper_distribution;
