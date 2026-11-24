import { jsx } from "react/jsx-runtime";
import { LikeC4ModelProvider as LikeC4ModelProvider$1, LikeC4View as LikeC4View$1, ReactLikeC4 as ReactLikeC4$1 } from "likec4/react";
import { atom, createHooksForModel } from "likec4/vite-plugin/internal";
// likec4:plugin/default/icons.jsx
var Icons = {};
function IconRenderer({ node, ...props }) {
	const IconComponent = Icons[node.icon ?? ""];
	if (!IconComponent) return null;
	return jsx(IconComponent, props);
}
// likec4:plugin/default/model.js
var $likec4data = atom({
	_stage: "layouted",
	projectId: "default",
	project: {
		id: "default",
		title: "default"
	},
	specification: {
		tags: {},
		elements: {
			system: { style: {} },
			container: { style: {} },
			component: { style: {} },
			store: { style: { shape: "storage" } },
			object: { style: { shape: "storage" } },
			external: { style: {} }
		},
		relationships: {},
		deployments: {},
		metadataKeys: ["catalogId", "evidenceStatus"],
		customColors: {
			"trace-frontend": {
				elements: {
					fill: "#075985",
					stroke: "#003861",
					hiContrast: "#c5fcff",
					loContrast: "#b1e7ff"
				},
				relationships: {
					line: "#054364",
					label: "#c5fcff",
					labelBg: "#075985"
				}
			},
			"trace-api": {
				elements: {
					fill: "#5b21b6",
					stroke: "#2d008f",
					hiContrast: "#fff8ff",
					loContrast: "#ffe4ff"
				},
				relationships: {
					line: "#441989",
					label: "#fff8ff",
					labelBg: "#5b21b6"
				}
			},
			"trace-backend": {
				elements: {
					fill: "#1e40af",
					stroke: "#002188",
					hiContrast: "#deddff",
					loContrast: "#c9c9ff"
				},
				relationships: {
					line: "#173083",
					label: "#deddff",
					labelBg: "#1e40af"
				}
			},
			"trace-database": {
				elements: {
					fill: "#115e59",
					stroke: "#003c38",
					hiContrast: "#bcfffc",
					loContrast: "#a8efe7"
				},
				relationships: {
					line: "#0d4743",
					label: "#bcfffc",
					labelBg: "#115e59"
				}
			},
			"trace-external": {
				elements: {
					fill: "#9d174d",
					stroke: "#73002d",
					hiContrast: "#fffaff",
					loContrast: "#ffe5ff"
				},
				relationships: {
					line: "#76113a",
					label: "#fffaff",
					labelBg: "#9d174d"
				}
			},
			"trace-untraced": {
				elements: {
					fill: "#3f3f46",
					stroke: "#202026",
					hiContrast: "#dcdce5",
					loContrast: "#c8c8d1"
				},
				relationships: {
					line: "#2f2f35",
					label: "#dcdce5",
					labelBg: "#3f3f46"
				}
			}
		}
	},
	elements: {
		platform: {
			metadata: {
				catalogId: "platform",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-backend",
				shape: "rectangle",
				border: "dashed",
				opacity: 100
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-web/src/menus.ts#L135-L147" }],
			title: "Analytics Platform",
			kind: "system",
			id: "platform"
		},
		analytics: {
			metadata: {
				catalogId: "analytics",
				evidenceStatus: "unknown"
			},
			style: {
				color: "trace-untraced",
				shape: "bucket"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/docs/adr/0095-dual-backend-fastify-core-fastapi-analytics.md#L6-L9" }],
			title: "사내 분석 서버 (미추적)",
			kind: "external",
			id: "analytics"
		},
		"platform.platform_web": {
			metadata: {
				catalogId: "platform_web",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-frontend",
				shape: "browser",
				border: "solid",
				opacity: 100
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-web/src/menus.ts#L135-L147" }],
			title: "platform-web",
			kind: "container",
			id: "platform.platform_web"
		},
		"platform.platform_api": {
			metadata: {
				catalogId: "platform_api",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-api",
				shape: "component",
				border: "dotted",
				opacity: 100
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/server.ts#L747-L765" }],
			title: "platform-api",
			kind: "container",
			id: "platform.platform_api"
		},
		"platform.postgresql": {
			metadata: {
				catalogId: "postgresql",
				evidenceStatus: "verified"
			},
			style: {
				shape: "storage",
				color: "trace-database",
				border: "solid",
				opacity: 100
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/client.ts#L51-L70" }],
			title: "PostgreSQL",
			kind: "store",
			id: "platform.postgresql"
		},
		"platform.storybook": {
			metadata: {
				catalogId: "storybook",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-external",
				shape: "document"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/.github/workflows/pages.yml#L42-L53" }],
			title: "Storybook",
			kind: "external",
			id: "platform.storybook"
		},
		"platform.platform_web.finding": {
			metadata: {
				catalogId: "finding",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-frontend",
				shape: "browser",
				border: "solid",
				opacity: 100
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/platform/findings/src/index.ts#L24-L41" }],
			title: "Finding",
			kind: "component",
			id: "platform.platform_web.finding"
		},
		"platform.platform_api.list_operation": {
			metadata: {
				catalogId: "list_operation",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-api",
				shape: "component"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/routes.ts#L88-L129" }],
			title: "GET /findings",
			kind: "component",
			id: "platform.platform_api.list_operation"
		},
		"platform.platform_api.list_handler": {
			metadata: {
				catalogId: "list_handler",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-api",
				shape: "component"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/routes.ts#L88-L129" }],
			title: "GET /findings handler",
			kind: "component",
			id: "platform.platform_api.list_handler"
		},
		"platform.platform_api.detail_operation": {
			metadata: {
				catalogId: "detail_operation",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-api",
				shape: "component"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/routes.ts#L131-L155" }],
			title: "GET /findings/:id",
			kind: "component",
			id: "platform.platform_api.detail_operation"
		},
		"platform.platform_api.detail_handler": {
			metadata: {
				catalogId: "detail_handler",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-api",
				shape: "component"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/routes.ts#L131-L155" }],
			title: "GET /findings/:id handler",
			kind: "component",
			id: "platform.platform_api.detail_handler"
		},
		"platform.platform_api.patch_operation": {
			metadata: {
				catalogId: "patch_operation",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-api",
				shape: "component"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/routes.ts#L229-L265" }],
			title: "PATCH /findings/:id",
			kind: "component",
			id: "platform.platform_api.patch_operation"
		},
		"platform.platform_api.patch_handler": {
			metadata: {
				catalogId: "patch_handler",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-api",
				shape: "component"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/routes.ts#L229-L265" }],
			title: "PATCH /findings/:id handler",
			kind: "component",
			id: "platform.platform_api.patch_handler"
		},
		"platform.platform_api.finding_service": {
			metadata: {
				catalogId: "finding_service",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-backend",
				shape: "rectangle"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/service.ts#L20-L37" }],
			title: "createFindingsService",
			kind: "component",
			id: "platform.platform_api.finding_service"
		},
		"platform.platform_api.list_findings": {
			metadata: {
				catalogId: "list_findings",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-backend",
				shape: "rectangle"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/record.ts#L100-L126" }],
			title: "listFindings",
			kind: "component",
			id: "platform.platform_api.list_findings"
		},
		"platform.platform_api.get_finding": {
			metadata: {
				catalogId: "get_finding",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-backend",
				shape: "rectangle"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/record.ts#L65-L81" }],
			title: "getFinding",
			kind: "component",
			id: "platform.platform_api.get_finding"
		},
		"platform.platform_api.patch_finding": {
			metadata: {
				catalogId: "patch_finding",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-backend",
				shape: "rectangle"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/record.ts#L168-L190" }],
			title: "patchFinding",
			kind: "component",
			id: "platform.platform_api.patch_finding"
		},
		"platform.platform_api.list_findings_by_workspace": {
			metadata: {
				catalogId: "list_findings_by_workspace",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-backend",
				shape: "rectangle"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/repo-read.ts#L158-L186" }],
			title: "listFindingsByWorkspace",
			kind: "component",
			id: "platform.platform_api.list_findings_by_workspace"
		},
		"platform.platform_api.count_list_rows": {
			metadata: {
				catalogId: "count_list_rows",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-backend",
				shape: "rectangle"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/repo-read.ts#L158-L186" }],
			title: "countListRows",
			kind: "component",
			id: "platform.platform_api.count_list_rows"
		},
		"platform.platform_api.execution_predicate": {
			metadata: {
				catalogId: "execution_predicate",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-backend",
				shape: "rectangle"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/recovery-read.ts#L11-L13" }],
			title: "findingExecutionPredicate",
			kind: "component",
			id: "platform.platform_api.execution_predicate"
		},
		"platform.platform_api.find_by_id": {
			metadata: {
				catalogId: "find_by_id",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-backend",
				shape: "rectangle"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/repo-read.ts#L66-L82" }],
			title: "findFindingById",
			kind: "component",
			id: "platform.platform_api.find_by_id"
		},
		"platform.platform_api.find_source_link": {
			metadata: {
				catalogId: "find_source_link",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-backend",
				shape: "rectangle"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/repo-read.ts#L207-L231" }],
			title: "findCreatedFindingSourceLink",
			kind: "component",
			id: "platform.platform_api.find_source_link"
		},
		"platform.platform_api.lock_finding": {
			metadata: {
				catalogId: "lock_finding",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-backend",
				shape: "rectangle"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/repo.ts#L123-L139" }],
			title: "lockFindingById",
			kind: "component",
			id: "platform.platform_api.lock_finding"
		},
		"platform.platform_api.update_status": {
			metadata: {
				catalogId: "update_status",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-backend",
				shape: "rectangle"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/repo.ts#L194-L245" }],
			title: "updateFindingStatus",
			kind: "component",
			id: "platform.platform_api.update_status"
		},
		"platform.platform_api.insert_comment": {
			metadata: {
				catalogId: "insert_comment",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-backend",
				shape: "rectangle"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/repo.ts#L194-L245" }],
			title: "insertFindingComment",
			kind: "component",
			id: "platform.platform_api.insert_comment"
		},
		"platform.platform_api.validate_owner": {
			metadata: {
				catalogId: "validate_owner",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-backend",
				shape: "rectangle"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/record.ts#L214-L232" }],
			title: "validateOwner",
			kind: "component",
			id: "platform.platform_api.validate_owner"
		},
		"platform.platform_api.find_owner_team": {
			metadata: {
				catalogId: "find_owner_team",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-backend",
				shape: "rectangle"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/core/responsibility-read-projections.ts#L6-L13" }],
			title: "findResponsibilityTeam",
			kind: "component",
			id: "platform.platform_api.find_owner_team"
		},
		"platform.platform_api.lock_owner_actor": {
			metadata: {
				catalogId: "lock_owner_actor",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-backend",
				shape: "rectangle"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/auth/actor-lookup.ts#L64-L82" }],
			title: "lockWorkspaceActor",
			kind: "component",
			id: "platform.platform_api.lock_owner_actor"
		},
		"platform.platform_api.update_owner": {
			metadata: {
				catalogId: "update_owner",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-backend",
				shape: "rectangle"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/repo.ts#L364-L381" }],
			title: "updateFindingOwner",
			kind: "component",
			id: "platform.platform_api.update_owner"
		},
		"platform.platform_api.lock_recovery": {
			metadata: {
				catalogId: "lock_recovery",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-backend",
				shape: "rectangle"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/recovery-command-lock.ts#L4-L9" }],
			title: "lockRecoveryCommand",
			kind: "component",
			id: "platform.platform_api.lock_recovery"
		},
		"platform.platform_api.idempotency": {
			metadata: {
				catalogId: "idempotency",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-backend",
				shape: "rectangle"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/core/idempotency/idempotency-service.ts#L144-L175" }],
			title: "runIdempotent",
			kind: "component",
			id: "platform.platform_api.idempotency"
		},
		"platform.platform_api.audit": {
			metadata: {
				catalogId: "audit",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-backend",
				shape: "rectangle"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/core/audit/audit-service.ts#L43-L61" }],
			title: "auditService.record",
			kind: "component",
			id: "platform.platform_api.audit"
		},
		"platform.platform_api.owner_recovery": {
			metadata: {
				catalogId: "owner_recovery",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-backend",
				shape: "rectangle"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/dashboard/recorder.ts#L52-L68" }],
			title: "RecoveryRecorder",
			kind: "component",
			id: "platform.platform_api.owner_recovery"
		},
		"platform.platform_api.outcome_recovery": {
			metadata: {
				catalogId: "outcome_recovery",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-backend",
				shape: "rectangle"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/surveys/recovery-presentation.ts#L36-L105" }],
			title: "OutcomeRecoveryRecorder",
			kind: "component",
			id: "platform.platform_api.outcome_recovery"
		},
		"platform.platform_api.finding_auth": {
			metadata: {
				catalogId: "finding_auth",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-backend",
				shape: "rectangle"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/authorization.ts#L18-L98" }],
			title: "Finding authorization",
			kind: "component",
			id: "platform.platform_api.finding_auth"
		},
		"platform.platform_api.list_system_candidates": {
			metadata: {
				catalogId: "list_system_candidates",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-backend",
				shape: "rectangle"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/repo-read.ts#L188-L198" }],
			title: "listPrimaryManagedSystemIds",
			kind: "component",
			id: "platform.platform_api.list_system_candidates"
		},
		"platform.platform_api.permission_check": {
			metadata: {
				catalogId: "permission_check",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-backend",
				shape: "rectangle"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/permissions/check-service.ts#L171-L194" }],
			title: "CheckService.checkCapability",
			kind: "component",
			id: "platform.platform_api.permission_check"
		},
		"platform.platform_api.highlight_query": {
			metadata: {
				catalogId: "highlight_query",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-backend",
				shape: "rectangle"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/routes.ts#L346-L370" }],
			title: "listEvidenceHighlightsByFinding",
			kind: "component",
			id: "platform.platform_api.highlight_query"
		},
		"platform.platform_api.dynamic_sql": {
			metadata: {
				catalogId: "dynamic_sql",
				evidenceStatus: "unknown"
			},
			style: {
				color: "trace-untraced",
				shape: "bucket"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/repo-read.ts#L123-L156" }],
			title: "런타임 SQL 조합 (미추적)",
			kind: "component",
			id: "platform.platform_api.dynamic_sql"
		},
		"platform.postgresql.findings": {
			metadata: {
				catalogId: "findings",
				evidenceStatus: "verified"
			},
			style: {
				shape: "storage",
				color: "trace-database"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/finding.ts#L15-L92" }],
			title: "finding.findings",
			kind: "object",
			id: "platform.postgresql.findings"
		},
		"platform.postgresql.finding_comments": {
			metadata: {
				catalogId: "finding_comments",
				evidenceStatus: "verified"
			},
			style: {
				shape: "storage",
				color: "trace-database"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/finding.ts#L94-L132" }],
			title: "finding.finding_comments",
			kind: "object",
			id: "platform.postgresql.finding_comments"
		},
		"platform.postgresql.evidence_highlights": {
			metadata: {
				catalogId: "evidence_highlights",
				evidenceStatus: "verified"
			},
			style: {
				shape: "storage",
				color: "trace-database"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/finding.ts#L134-L184" }],
			title: "finding.evidence_highlights",
			kind: "object",
			id: "platform.postgresql.evidence_highlights"
		},
		"platform.postgresql.audit_log": {
			metadata: {
				catalogId: "audit_log",
				evidenceStatus: "verified"
			},
			style: {
				shape: "storage",
				color: "trace-database"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/core.ts#L249-L255" }],
			title: "core.audit_log",
			kind: "object",
			id: "platform.postgresql.audit_log"
		},
		"platform.postgresql.idempotency_keys": {
			metadata: {
				catalogId: "idempotency_keys",
				evidenceStatus: "verified"
			},
			style: {
				shape: "storage",
				color: "trace-database"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/core.ts#L591-L602" }],
			title: "core.idempotency_keys",
			kind: "object",
			id: "platform.postgresql.idempotency_keys"
		},
		"platform.postgresql.entity_links_app": {
			metadata: {
				catalogId: "entity_links_app",
				evidenceStatus: "verified"
			},
			style: {
				shape: "storage",
				color: "trace-database"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/migrations/0064_canonical_read_boundary.sql#L20-L35" }],
			title: "core.entity_links_app",
			kind: "object",
			id: "platform.postgresql.entity_links_app"
		},
		"platform.postgresql.workspaces": {
			metadata: {
				catalogId: "workspaces",
				evidenceStatus: "verified"
			},
			style: {
				shape: "storage",
				color: "trace-database"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/core.ts#L50-L55" }],
			title: "core.workspaces",
			kind: "object",
			id: "platform.postgresql.workspaces"
		},
		"platform.postgresql.actors": {
			metadata: {
				catalogId: "actors",
				evidenceStatus: "verified"
			},
			style: {
				shape: "storage",
				color: "trace-database"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/core.ts#L97-L105" }],
			title: "core.actors",
			kind: "object",
			id: "platform.postgresql.actors"
		},
		"platform.postgresql.teams": {
			metadata: {
				catalogId: "teams",
				evidenceStatus: "verified"
			},
			style: {
				shape: "storage",
				color: "trace-database"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/core.ts#L373-L381" }],
			title: "core.teams",
			kind: "object",
			id: "platform.postgresql.teams"
		},
		"platform.postgresql.managed_systems": {
			metadata: {
				catalogId: "managed_systems",
				evidenceStatus: "verified"
			},
			style: {
				shape: "storage",
				color: "trace-database"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/core.ts#L401-L412" }],
			title: "core.managed_systems",
			kind: "object",
			id: "platform.postgresql.managed_systems"
		},
		"platform.postgresql.analytics_areas": {
			metadata: {
				catalogId: "analytics_areas",
				evidenceStatus: "verified"
			},
			style: {
				shape: "storage",
				color: "trace-database"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/core.ts#L459-L469" }],
			title: "core.analytics_areas",
			kind: "object",
			id: "platform.postgresql.analytics_areas"
		},
		"platform.postgresql.entity_links": {
			metadata: {
				catalogId: "entity_links",
				evidenceStatus: "verified"
			},
			style: {
				shape: "storage",
				color: "trace-database"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/core.ts#L493-L505" }],
			title: "core.entity_links",
			kind: "object",
			id: "platform.postgresql.entity_links"
		},
		"platform.postgresql.milestones": {
			metadata: {
				catalogId: "milestones",
				evidenceStatus: "verified"
			},
			style: {
				shape: "storage",
				color: "trace-database"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/task.ts#L19-L26" }],
			title: "task.milestones",
			kind: "object",
			id: "platform.postgresql.milestones"
		},
		"platform.postgresql.excerpt_approvals": {
			metadata: {
				catalogId: "excerpt_approvals",
				evidenceStatus: "verified"
			},
			style: {
				shape: "storage",
				color: "trace-database"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/survey.ts#L195-L203" }],
			title: "survey.survey_response_excerpt_approvals",
			kind: "object",
			id: "platform.postgresql.excerpt_approvals"
		},
		"platform.postgresql.recovery_identities": {
			metadata: {
				catalogId: "recovery_identities",
				evidenceStatus: "verified"
			},
			style: {
				shape: "storage",
				color: "trace-database"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/dashboard.ts#L17-L22" }],
			title: "dashboard.recovery_identities",
			kind: "object",
			id: "platform.postgresql.recovery_identities"
		},
		"platform.postgresql.recovery_history": {
			metadata: {
				catalogId: "recovery_history",
				evidenceStatus: "verified"
			},
			style: {
				shape: "storage",
				color: "trace-database"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/dashboard.ts#L47-L53" }],
			title: "dashboard.recovery_history",
			kind: "object",
			id: "platform.postgresql.recovery_history"
		},
		"platform.postgresql.outcome_identities": {
			metadata: {
				catalogId: "outcome_identities",
				evidenceStatus: "verified"
			},
			style: {
				shape: "storage",
				color: "trace-database"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/survey-recovery.ts#L17-L24" }],
			title: "survey.outcome_recovery_identities",
			kind: "object",
			id: "platform.postgresql.outcome_identities"
		},
		"platform.postgresql.outcome_history": {
			metadata: {
				catalogId: "outcome_history",
				evidenceStatus: "verified"
			},
			style: {
				shape: "storage",
				color: "trace-database"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/survey-recovery.ts#L54-L60" }],
			title: "survey.outcome_recovery_history",
			kind: "object",
			id: "platform.postgresql.outcome_history"
		},
		"platform.postgresql.permission_grants": {
			metadata: {
				catalogId: "permission_grants",
				evidenceStatus: "verified"
			},
			style: {
				shape: "storage",
				color: "trace-database"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/permission.ts#L60-L72" }],
			title: "permission.permission_grants",
			kind: "object",
			id: "platform.postgresql.permission_grants"
		},
		"platform.postgresql.permission_denies": {
			metadata: {
				catalogId: "permission_denies",
				evidenceStatus: "verified"
			},
			style: {
				shape: "storage",
				color: "trace-database"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/permission.ts#L111-L125" }],
			title: "permission.permission_denies",
			kind: "object",
			id: "platform.postgresql.permission_denies"
		},
		"platform.platform_web.finding.finding_screen_route": {
			metadata: {
				catalogId: "finding_screen_route",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-frontend",
				shape: "browser"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/platform/findings/src/index.ts#L24-L41" }],
			title: "/flow/findings",
			kind: "component",
			id: "platform.platform_web.finding.finding_screen_route"
		},
		"platform.platform_web.finding.feature_findings": {
			metadata: {
				catalogId: "feature_findings",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-frontend",
				shape: "browser"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/platform/findings/src/pages/FeatureFindings.tsx#L11-L20" }],
			title: "FeatureFindings",
			kind: "component",
			id: "platform.platform_web.finding.feature_findings"
		},
		"platform.platform_web.finding.findings_screen": {
			metadata: {
				catalogId: "findings_screen",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-frontend",
				shape: "browser"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/packages/feature/screens/src/features/findings/routes/FindingsScreen.tsx#L211-L232" }],
			title: "FindingsScreen",
			kind: "component",
			id: "platform.platform_web.finding.findings_screen"
		},
		"platform.platform_web.finding.use_findings_pages": {
			metadata: {
				catalogId: "use_findings_pages",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-frontend",
				shape: "browser"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/packages/feature/screens/src/features/findings/hooks/useFindingsList.ts#L68-L82" }],
			title: "useFindingsPages",
			kind: "component",
			id: "platform.platform_web.finding.use_findings_pages"
		},
		"platform.platform_web.finding.list_shell": {
			metadata: {
				catalogId: "list_shell",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-frontend",
				shape: "browser"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/packages/feature/screens/src/features/findings/routes/FindingsScreen.tsx#L353-L365" }],
			title: "ListShell",
			kind: "component",
			id: "platform.platform_web.finding.list_shell"
		},
		"platform.platform_web.finding.finding_drawer": {
			metadata: {
				catalogId: "finding_drawer",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-frontend",
				shape: "browser"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/platform/findings/src/pages/FindingDrawer.tsx#L8-L13" }],
			title: "FindingDetailDrawer",
			kind: "component",
			id: "platform.platform_web.finding.finding_drawer"
		},
		"platform.platform_web.finding.feature_detail_drawer": {
			metadata: {
				catalogId: "feature_detail_drawer",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-frontend",
				shape: "browser"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/packages/feature/bridge/src/feature/FeatureDetailDrawer.tsx#L1-L20" }],
			title: "FeatureDetailDrawer",
			kind: "component",
			id: "platform.platform_web.finding.feature_detail_drawer"
		},
		"platform.platform_web.finding.detail_drawer": {
			metadata: {
				catalogId: "detail_drawer",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-frontend",
				shape: "browser"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/packages/feature/bridge/src/feature/FeatureDetailDrawer.tsx#L1-L20" }],
			title: "DetailDrawer",
			kind: "component",
			id: "platform.platform_web.finding.detail_drawer"
		},
		"platform.platform_web.finding.finding_detail_parts": {
			metadata: {
				catalogId: "finding_detail_parts",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-frontend",
				shape: "browser"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/packages/feature/screens/src/features/findings/components/FindingDetail/FindingDetailParts.tsx#L92-L101" }],
			title: "useFindingDetailParts",
			kind: "component",
			id: "platform.platform_web.finding.finding_detail_parts"
		},
		"platform.platform_web.finding.use_finding_detail": {
			metadata: {
				catalogId: "use_finding_detail",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-frontend",
				shape: "browser"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/packages/feature/screens/src/features/findings/hooks/useFindingDetail.ts#L8-L20" }],
			title: "useFindingDetail",
			kind: "component",
			id: "platform.platform_web.finding.use_finding_detail"
		},
		"platform.platform_web.finding.full_finding_detail": {
			metadata: {
				catalogId: "full_finding_detail",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-frontend",
				shape: "browser"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/packages/feature/screens/src/features/findings/components/FindingDetail/FullFindingDetail.tsx#L55-L81" }],
			title: "FullFindingDetail",
			kind: "component",
			id: "platform.platform_web.finding.full_finding_detail"
		},
		"platform.platform_web.finding.detail_controller": {
			metadata: {
				catalogId: "detail_controller",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-frontend",
				shape: "browser"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/packages/feature/screens/src/features/findings/components/FindingDetail/useFindingDetailController.ts#L137-L153" }],
			title: "useFindingDetailController",
			kind: "component",
			id: "platform.platform_web.finding.detail_controller"
		},
		"platform.platform_web.finding.status_mutation": {
			metadata: {
				catalogId: "status_mutation",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-frontend",
				shape: "browser"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/packages/feature/screens/src/features/findings/hooks/useFindingStatusMutation.ts#L23-L31" }],
			title: "useFindingStatusMutation",
			kind: "component",
			id: "platform.platform_web.finding.status_mutation"
		},
		"platform.platform_web.finding.owner_field": {
			metadata: {
				catalogId: "owner_field",
				evidenceStatus: "verified"
			},
			style: {
				color: "trace-frontend",
				shape: "browser"
			},
			links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/packages/feature/screens/src/features/findings/components/FindingDetail/FindingOwnerField.tsx#L81-L91" }],
			title: "FindingOwnerField",
			kind: "component",
			id: "platform.platform_web.finding.owner_field"
		}
	},
	relations: {
		"1300455": {
			source: { model: "platform.platform_api.list_findings" },
			target: { model: "platform.platform_api.finding_auth" },
			id: "1300455",
			title: "호출"
		},
		"10owq6p": {
			source: { model: "platform.platform_web" },
			target: { model: "platform.platform_api" },
			id: "10owq6p",
			title: "호출"
		},
		m6j0qu: {
			source: { model: "platform.platform_api" },
			target: { model: "platform.postgresql" },
			id: "m6j0qu",
			title: "의존"
		},
		gcwoaa: {
			source: { model: "platform.platform_web.finding.finding_screen_route" },
			target: { model: "platform.platform_web.finding.feature_findings" },
			id: "gcwoaa",
			title: "렌더링"
		},
		hp9ag6: {
			source: { model: "platform.platform_web.finding.feature_findings" },
			target: { model: "platform.platform_web.finding.findings_screen" },
			id: "hp9ag6",
			title: "렌더링"
		},
		lacobx: {
			source: { model: "platform.platform_web.finding.feature_findings" },
			target: { model: "platform.platform_web.finding.finding_drawer" },
			id: "lacobx",
			title: "렌더링"
		},
		vg6vsq: {
			source: { model: "platform.platform_web.finding.findings_screen" },
			target: { model: "platform.platform_web.finding.list_shell" },
			id: "vg6vsq",
			title: "렌더링"
		},
		"1kslyir": {
			source: { model: "platform.platform_web.finding.findings_screen" },
			target: { model: "platform.platform_web.finding.use_findings_pages" },
			id: "1kslyir",
			title: "호출"
		},
		"7kx9cf": {
			source: { model: "platform.platform_web.finding.finding_drawer" },
			target: { model: "platform.platform_web.finding.finding_detail_parts" },
			id: "7kx9cf",
			title: "호출"
		},
		glqoph: {
			source: { model: "platform.platform_web.finding.finding_drawer" },
			target: { model: "platform.platform_web.finding.feature_detail_drawer" },
			id: "glqoph",
			title: "렌더링"
		},
		"1nbwz1c": {
			source: { model: "platform.platform_web.finding.feature_detail_drawer" },
			target: { model: "platform.platform_web.finding.detail_drawer" },
			id: "1nbwz1c",
			title: "렌더링"
		},
		uxuhzj: {
			source: { model: "platform.platform_web.finding.finding_detail_parts" },
			target: { model: "platform.platform_web.finding.use_finding_detail" },
			id: "uxuhzj",
			title: "호출"
		},
		wojw8u: {
			source: { model: "platform.platform_web.finding.finding_detail_parts" },
			target: { model: "platform.platform_web.finding.full_finding_detail" },
			id: "wojw8u",
			title: "렌더링"
		},
		"1q0atvf": {
			source: { model: "platform.platform_web.finding.full_finding_detail" },
			target: { model: "platform.platform_web.finding.detail_controller" },
			id: "1q0atvf",
			title: "호출"
		},
		wz6r3o: {
			source: { model: "platform.platform_web.finding.full_finding_detail" },
			target: { model: "platform.platform_web.finding.owner_field" },
			id: "wz6r3o",
			title: "렌더링"
		},
		"14gzkv8": {
			source: { model: "platform.platform_web.finding.detail_controller" },
			target: { model: "platform.platform_web.finding.status_mutation" },
			id: "14gzkv8",
			title: "호출"
		},
		"1331s37": {
			source: { model: "platform.platform_web.finding.use_findings_pages" },
			target: { model: "platform.platform_api.list_operation" },
			id: "1331s37",
			title: "호출"
		},
		"18cfw8f": {
			source: { model: "platform.platform_api.list_handler" },
			target: { model: "platform.platform_api.list_operation" },
			id: "18cfw8f",
			title: "구현"
		},
		"1d7owul": {
			source: { model: "platform.platform_api.list_handler" },
			target: { model: "platform.platform_api.list_findings" },
			id: "1d7owul",
			title: "호출"
		},
		dsok5i: {
			source: { model: "platform.platform_web.finding.use_finding_detail" },
			target: { model: "platform.platform_api.detail_operation" },
			id: "dsok5i",
			title: "호출"
		},
		"1xll0yt": {
			source: { model: "platform.platform_api.detail_handler" },
			target: { model: "platform.platform_api.detail_operation" },
			id: "1xll0yt",
			title: "구현"
		},
		bbe0s1: {
			source: { model: "platform.platform_api.detail_handler" },
			target: { model: "platform.platform_api.get_finding" },
			id: "bbe0s1",
			title: "호출"
		},
		"1qrgdzr": {
			source: { model: "platform.platform_web.finding.status_mutation" },
			target: { model: "platform.platform_api.patch_operation" },
			id: "1qrgdzr",
			title: "호출"
		},
		"1hf8c1s": {
			source: { model: "platform.platform_api.patch_handler" },
			target: { model: "platform.platform_api.patch_operation" },
			id: "1hf8c1s",
			title: "구현"
		},
		"1tjsa35": {
			source: { model: "platform.platform_api.patch_handler" },
			target: { model: "platform.platform_api.patch_finding" },
			id: "1tjsa35",
			title: "호출"
		},
		"1ypjaic": {
			source: { model: "platform.platform_web.finding.owner_field" },
			target: { model: "platform.platform_api.patch_operation" },
			id: "1ypjaic",
			title: "호출"
		},
		"1oez1w0": {
			source: { model: "platform.platform_api.list_findings" },
			target: { model: "platform.platform_api.list_findings_by_workspace" },
			id: "1oez1w0",
			title: "호출"
		},
		"9o0fxu": {
			source: { model: "platform.platform_api.list_findings" },
			target: { model: "platform.platform_api.count_list_rows" },
			id: "9o0fxu",
			title: "호출"
		},
		lbr8fv: {
			source: { model: "platform.platform_api.finding_auth" },
			target: { model: "platform.platform_api.list_system_candidates" },
			id: "lbr8fv",
			title: "호출"
		},
		ni21bd: {
			source: { model: "platform.platform_api.finding_auth" },
			target: { model: "platform.platform_api.permission_check" },
			id: "ni21bd",
			title: "호출"
		},
		"1uykqxh": {
			source: { model: "platform.platform_api.get_finding" },
			target: { model: "platform.platform_api.find_by_id" },
			id: "1uykqxh",
			title: "호출"
		},
		"1exn3v9": {
			source: { model: "platform.platform_api.get_finding" },
			target: { model: "platform.platform_api.finding_auth" },
			id: "1exn3v9",
			title: "호출"
		},
		"2lqr14": {
			source: { model: "platform.platform_api.get_finding" },
			target: { model: "platform.platform_api.find_source_link" },
			id: "2lqr14",
			title: "호출"
		},
		"1ivw8oe": {
			source: { model: "platform.platform_api.patch_finding" },
			target: { model: "platform.platform_api.lock_recovery" },
			id: "1ivw8oe",
			title: "호출"
		},
		"1mvtk11": {
			source: { model: "platform.platform_api.patch_finding" },
			target: { model: "platform.platform_api.idempotency" },
			id: "1mvtk11",
			title: "호출"
		},
		xmyzfu: {
			source: { model: "platform.platform_api.patch_finding" },
			target: { model: "platform.platform_api.lock_finding" },
			id: "xmyzfu",
			title: "호출"
		},
		"1rs1bmv": {
			source: { model: "platform.platform_api.patch_finding" },
			target: { model: "platform.platform_api.find_by_id" },
			id: "1rs1bmv",
			title: "호출"
		},
		"14xvdlz": {
			source: { model: "platform.platform_api.patch_finding" },
			target: { model: "platform.platform_api.finding_auth" },
			id: "14xvdlz",
			title: "호출"
		},
		"1g7590m": {
			source: { model: "platform.platform_api.patch_finding" },
			target: { model: "platform.platform_api.owner_recovery" },
			id: "1g7590m",
			title: "호출"
		},
		u2xjv0: {
			source: { model: "platform.platform_api.patch_finding" },
			target: { model: "platform.platform_api.outcome_recovery" },
			id: "u2xjv0",
			title: "호출"
		},
		"1xk675t": {
			source: { model: "platform.platform_api.patch_finding" },
			target: { model: "platform.platform_api.validate_owner" },
			id: "1xk675t",
			title: "호출"
		},
		"3goadp": {
			source: { model: "platform.platform_api.validate_owner" },
			target: { model: "platform.platform_api.find_owner_team" },
			id: "3goadp",
			title: "호출"
		},
		"134r3w2": {
			source: { model: "platform.platform_api.validate_owner" },
			target: { model: "platform.platform_api.lock_owner_actor" },
			id: "134r3w2",
			title: "호출"
		},
		"2hrk41": {
			source: { model: "platform.platform_api.patch_finding" },
			target: { model: "platform.platform_api.update_owner" },
			id: "2hrk41",
			title: "호출"
		},
		"1f1c885": {
			source: { model: "platform.platform_api.patch_finding" },
			target: { model: "platform.platform_api.find_source_link" },
			id: "1f1c885",
			title: "호출"
		},
		kk3m12: {
			source: { model: "platform.platform_api.patch_finding" },
			target: { model: "platform.platform_api.update_status" },
			id: "kk3m12",
			title: "호출"
		},
		"2aqv9k": {
			source: { model: "platform.platform_api.patch_finding" },
			target: { model: "platform.platform_api.insert_comment" },
			id: "2aqv9k",
			title: "호출"
		},
		"1pq2w4f": {
			source: { model: "platform.platform_api.patch_finding" },
			target: { model: "platform.platform_api.audit" },
			id: "1pq2w4f",
			title: "호출"
		},
		hirzir: {
			source: { model: "platform.platform_api.list_findings_by_workspace" },
			target: { model: "platform.postgresql.findings" },
			id: "hirzir",
			title: "읽기"
		},
		"1s3ohny": {
			source: { model: "platform.platform_api.list_findings_by_workspace" },
			target: { model: "platform.platform_api.execution_predicate" },
			id: "1s3ohny",
			title: "의존"
		},
		"1yrhph9": {
			source: { model: "platform.platform_api.list_findings_by_workspace" },
			target: { model: "platform.platform_api.dynamic_sql" },
			id: "1yrhph9",
			title: "실행 SQL 미추적"
		},
		"14s627x": {
			source: { model: "platform.platform_api.count_list_rows" },
			target: { model: "platform.postgresql.findings" },
			id: "14s627x",
			title: "읽기"
		},
		"1o5h8x2": {
			source: { model: "platform.platform_api.count_list_rows" },
			target: { model: "platform.platform_api.execution_predicate" },
			id: "1o5h8x2",
			title: "의존"
		},
		"1qh15hz": {
			source: { model: "platform.platform_api.count_list_rows" },
			target: { model: "platform.platform_api.dynamic_sql" },
			id: "1qh15hz",
			title: "실행 SQL 미추적"
		},
		"1jj8s23": {
			source: { model: "platform.platform_api.execution_predicate" },
			target: { model: "platform.postgresql.entity_links_app" },
			id: "1jj8s23",
			title: "읽기"
		},
		"1hbxmhs": {
			source: { model: "platform.platform_api.list_system_candidates" },
			target: { model: "platform.postgresql.findings" },
			id: "1hbxmhs",
			title: "읽기"
		},
		bwqwxv: {
			source: { model: "platform.platform_api.permission_check" },
			target: { model: "platform.postgresql.permission_grants" },
			id: "bwqwxv",
			title: "읽기"
		},
		"19kjy6n": {
			source: { model: "platform.platform_api.permission_check" },
			target: { model: "platform.postgresql.permission_denies" },
			id: "19kjy6n",
			title: "읽기"
		},
		"1kpnxme": {
			source: { model: "platform.platform_api.find_by_id" },
			target: { model: "platform.postgresql.findings" },
			id: "1kpnxme",
			title: "읽기"
		},
		"1khv6zn": {
			source: { model: "platform.platform_api.find_source_link" },
			target: { model: "platform.postgresql.entity_links_app" },
			id: "1khv6zn",
			title: "읽기"
		},
		"1en0bme": {
			source: { model: "platform.platform_api.lock_finding" },
			target: { model: "platform.postgresql.findings" },
			id: "1en0bme",
			title: "읽기"
		},
		y6kzg: {
			source: { model: "platform.platform_api.update_status" },
			target: { model: "platform.postgresql.findings" },
			id: "y6kzg",
			title: "쓰기"
		},
		"1ofpm6u": {
			source: { model: "platform.platform_api.insert_comment" },
			target: { model: "platform.postgresql.finding_comments" },
			id: "1ofpm6u",
			title: "쓰기"
		},
		"108avcf": {
			source: { model: "platform.platform_api.update_owner" },
			target: { model: "platform.postgresql.findings" },
			id: "108avcf",
			title: "쓰기"
		},
		"135zc0y": {
			source: { model: "platform.platform_api.find_owner_team" },
			target: { model: "platform.postgresql.teams" },
			id: "135zc0y",
			title: "읽기"
		},
		"1j40cr1": {
			source: { model: "platform.platform_api.lock_owner_actor" },
			target: { model: "platform.postgresql.actors" },
			id: "1j40cr1",
			title: "읽기"
		},
		hhxgf4: {
			source: { model: "platform.platform_api.audit" },
			target: { model: "platform.postgresql.audit_log" },
			id: "hhxgf4",
			title: "쓰기"
		},
		xt14qp: {
			source: { model: "platform.platform_api.idempotency" },
			target: { model: "platform.postgresql.idempotency_keys" },
			id: "xt14qp",
			title: "읽기"
		},
		"12i35ex": {
			source: { model: "platform.platform_api.idempotency" },
			target: { model: "platform.postgresql.idempotency_keys" },
			id: "12i35ex",
			title: "쓰기"
		},
		"1nhgpu": {
			source: { model: "platform.platform_api.owner_recovery" },
			target: { model: "platform.postgresql.recovery_identities" },
			id: "1nhgpu",
			title: "읽기"
		},
		o6i6wx: {
			source: { model: "platform.platform_api.owner_recovery" },
			target: { model: "platform.postgresql.recovery_identities" },
			id: "o6i6wx",
			title: "쓰기"
		},
		mmsatu: {
			source: { model: "platform.platform_api.owner_recovery" },
			target: { model: "platform.postgresql.recovery_history" },
			id: "mmsatu",
			title: "쓰기"
		},
		sg8pad: {
			source: { model: "platform.platform_api.outcome_recovery" },
			target: { model: "platform.postgresql.outcome_identities" },
			id: "sg8pad",
			title: "읽기"
		},
		"105lhhg": {
			source: { model: "platform.platform_api.outcome_recovery" },
			target: { model: "platform.postgresql.outcome_identities" },
			id: "105lhhg",
			title: "쓰기"
		},
		"1fxmt91": {
			source: { model: "platform.platform_api.outcome_recovery" },
			target: { model: "platform.postgresql.outcome_history" },
			id: "1fxmt91",
			title: "쓰기"
		},
		"12lqvrz": {
			source: { model: "platform.platform_api.highlight_query" },
			target: { model: "platform.postgresql.evidence_highlights" },
			id: "12lqvrz",
			title: "읽기"
		},
		"17urfq2": {
			source: { model: "platform.postgresql.entity_links_app" },
			target: { model: "platform.postgresql.entity_links" },
			id: "17urfq2",
			title: "읽기"
		}
	},
	globals: {
		predicates: {},
		dynamicPredicates: {},
		styles: {}
	},
	views: {
		index: {
			_stage: "layouted",
			_type: "element",
			id: "index",
			title: "Landscape view",
			description: null,
			autoLayout: { direction: "TB" },
			hash: "27Q_XOw6TTxDJjNswZxcA8ebqFS1xn58MkxN0L5_PgU",
			bounds: {
				x: 0,
				y: 0,
				width: 320,
				height: 480
			},
			nodes: [{
				id: "platform",
				parent: null,
				level: 0,
				children: [],
				inEdges: [],
				outEdges: [],
				title: "Analytics Platform",
				modelRef: "platform",
				shape: "rectangle",
				color: "trace-backend",
				style: {
					border: "dashed",
					opacity: 100,
					size: "md"
				},
				tags: [],
				metadata: {
					catalogId: "platform",
					evidenceStatus: "verified"
				},
				links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-web/src/menus.ts#L135-L147" }],
				kind: "system",
				x: 0,
				y: 0,
				width: 320,
				height: 180,
				labelBBox: {
					x: 78,
					y: 76,
					width: 164,
					height: 24
				}
			}, {
				id: "analytics",
				parent: null,
				level: 0,
				children: [],
				inEdges: [],
				outEdges: [],
				title: "사내 분석 서버 (미추적)",
				modelRef: "analytics",
				shape: "bucket",
				color: "trace-untraced",
				style: {
					opacity: 15,
					size: "md"
				},
				tags: [],
				metadata: {
					catalogId: "analytics",
					evidenceStatus: "unknown"
				},
				links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/docs/adr/0095-dual-backend-fastify-core-fastapi-analytics.md#L6-L9" }],
				kind: "external",
				x: 0,
				y: 300,
				width: 320,
				height: 180,
				labelBBox: {
					x: 68,
					y: 76,
					width: 184,
					height: 24
				}
			}],
			edges: []
		},
		platform_context: {
			_type: "element",
			tags: null,
			links: null,
			_stage: "layouted",
			sourcePath: "platform.c4",
			description: null,
			title: "시스템 컨텍스트",
			id: "platform_context",
			autoLayout: { direction: "TB" },
			hash: "-2NdncvurfEKaTbHyo_Swv1oiYm_0_CsEWQ2pqBlCk8",
			bounds: {
				x: 0,
				y: 0,
				width: 320,
				height: 480
			},
			nodes: [{
				id: "platform",
				parent: null,
				level: 0,
				children: [],
				inEdges: [],
				outEdges: [],
				title: "Analytics Platform",
				modelRef: "platform",
				shape: "rectangle",
				color: "trace-backend",
				style: {
					border: "dashed",
					opacity: 100,
					size: "md"
				},
				tags: [],
				metadata: {
					catalogId: "platform",
					evidenceStatus: "verified"
				},
				links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-web/src/menus.ts#L135-L147" }],
				kind: "system",
				x: 0,
				y: 0,
				width: 320,
				height: 180,
				labelBBox: {
					x: 78,
					y: 76,
					width: 164,
					height: 24
				}
			}, {
				id: "analytics",
				parent: null,
				level: 0,
				children: [],
				inEdges: [],
				outEdges: [],
				title: "사내 분석 서버 (미추적)",
				modelRef: "analytics",
				shape: "bucket",
				color: "trace-untraced",
				style: {
					opacity: 15,
					size: "md",
					padding: "xs"
				},
				tags: [],
				metadata: {
					catalogId: "analytics",
					evidenceStatus: "unknown"
				},
				links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/docs/adr/0095-dual-backend-fastify-core-fastapi-analytics.md#L6-L9" }],
				kind: "external",
				x: 0,
				y: 300,
				width: 320,
				height: 180,
				labelBBox: {
					x: 68,
					y: 76,
					width: 184,
					height: 24
				}
			}],
			edges: []
		},
		platform_containers: {
			_type: "element",
			tags: null,
			links: null,
			_stage: "layouted",
			sourcePath: "platform.c4",
			description: null,
			title: "컨테이너",
			id: "platform_containers",
			autoLayout: {
				direction: "TB",
				nodeSep: 25,
				rankSep: 35
			},
			hash: "fwJBTTVS9RpzGrV9IOF9QGsa2DlNDSvekH-6hH-aotU",
			bounds: {
				x: 0,
				y: 0,
				width: 953,
				height: 689
			},
			nodes: [
				{
					id: "platform",
					parent: null,
					level: 0,
					children: [
						"platform.platform_web",
						"platform.platform_api",
						"platform.postgresql",
						"platform.storybook"
					],
					inEdges: [],
					outEdges: [],
					title: "Analytics Platform",
					modelRef: "platform",
					shape: "rectangle",
					color: "trace-backend",
					style: {
						border: "dashed",
						opacity: 100,
						size: "sm",
						textSize: "xl"
					},
					tags: [],
					metadata: {
						catalogId: "platform",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-web/src/menus.ts#L135-L147" }],
					kind: "system",
					depth: 1,
					x: 8,
					y: 8,
					width: 585,
					height: 673,
					labelBBox: {
						x: 6,
						y: 0,
						width: 131,
						height: 15
					}
				},
				{
					id: "platform.platform_web",
					parent: "platform",
					level: 1,
					children: [],
					inEdges: [],
					outEdges: ["l61gf6"],
					title: "platform-web",
					modelRef: "platform.platform_web",
					shape: "browser",
					color: "trace-frontend",
					style: {
						border: "solid",
						opacity: 100,
						size: "sm",
						textSize: "xl"
					},
					tags: [],
					metadata: {
						catalogId: "platform_web",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-web/src/menus.ts#L135-L147" }],
					kind: "container",
					x: 48,
					y: 69,
					width: 240,
					height: 135,
					labelBBox: {
						x: 37,
						y: 49,
						width: 166,
						height: 32
					}
				},
				{
					id: "platform.platform_api",
					parent: "platform",
					level: 1,
					children: [],
					inEdges: ["l61gf6"],
					outEdges: ["1mmazqs"],
					title: "platform-api",
					modelRef: "platform.platform_api",
					shape: "component",
					color: "trace-api",
					style: {
						border: "dotted",
						opacity: 100,
						size: "sm",
						textSize: "xl"
					},
					tags: [],
					metadata: {
						catalogId: "platform_api",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/server.ts#L747-L765" }],
					kind: "container",
					x: 48,
					y: 287,
					width: 250,
					height: 135,
					labelBBox: {
						x: 49,
						y: 49,
						width: 152,
						height: 32
					}
				},
				{
					id: "platform.postgresql",
					parent: "platform",
					level: 1,
					children: [],
					inEdges: ["1mmazqs"],
					outEdges: [],
					title: "PostgreSQL",
					modelRef: "platform.postgresql",
					shape: "storage",
					color: "trace-database",
					style: {
						border: "solid",
						opacity: 100,
						size: "sm",
						textSize: "xl"
					},
					tags: [],
					metadata: {
						catalogId: "postgresql",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/client.ts#L51-L70" }],
					kind: "store",
					x: 53,
					y: 506,
					width: 240,
					height: 135,
					labelBBox: {
						x: 42,
						y: 49,
						width: 157,
						height: 32
					}
				},
				{
					id: "platform.storybook",
					parent: "platform",
					level: 1,
					children: [],
					inEdges: [],
					outEdges: [],
					title: "Storybook",
					modelRef: "platform.storybook",
					shape: "document",
					color: "trace-external",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "xl"
					},
					tags: [],
					metadata: {
						catalogId: "storybook",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/.github/workflows/pages.yml#L42-L53" }],
					kind: "external",
					x: 313,
					y: 69,
					width: 240,
					height: 135,
					labelBBox: {
						x: 55,
						y: 49,
						width: 130,
						height: 32
					}
				},
				{
					id: "analytics",
					parent: null,
					level: 0,
					children: [],
					inEdges: [],
					outEdges: [],
					title: "사내 분석 서버 (미추적)",
					modelRef: "analytics",
					shape: "bucket",
					color: "trace-untraced",
					style: {
						opacity: 15,
						size: "md",
						textSize: "md",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "analytics",
						evidenceStatus: "unknown"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/docs/adr/0095-dual-backend-fastify-core-fastapi-analytics.md#L6-L9" }],
					kind: "external",
					x: 633,
					y: 265,
					width: 320,
					height: 180,
					labelBBox: {
						x: 68,
						y: 76,
						width: 184,
						height: 24
					}
				}
			],
			edges: [{
				id: "l61gf6",
				parent: "platform",
				source: "platform.platform_web",
				target: "platform.platform_api",
				label: "호출",
				relations: [
					"10owq6p",
					"1331s37",
					"dsok5i",
					"1qrgdzr",
					"1ypjaic"
				],
				color: "gray",
				line: "dashed",
				head: "normal",
				points: [
					[170, 204],
					[170, 227],
					[171, 253],
					[171, 277]
				],
				labelBBox: {
					x: 171,
					y: 223,
					width: 40,
					height: 25
				}
			}, {
				id: "1mmazqs",
				parent: "platform",
				source: "platform.platform_api",
				target: "platform.postgresql",
				label: "의존",
				relations: [
					"m6j0qu",
					"hirzir",
					"14s627x",
					"1jj8s23",
					"1hbxmhs",
					"bwqwxv",
					"19kjy6n",
					"1kpnxme",
					"1khv6zn",
					"1en0bme",
					"y6kzg",
					"1ofpm6u",
					"108avcf",
					"135zc0y",
					"1j40cr1",
					"hhxgf4",
					"xt14qp",
					"12i35ex",
					"1nhgpu",
					"o6i6wx",
					"mmsatu",
					"sg8pad",
					"105lhhg",
					"1fxmt91",
					"12lqvrz"
				],
				color: "gray",
				line: "dashed",
				head: "normal",
				points: [
					[173, 423],
					[173, 445],
					[173, 471],
					[173, 495]
				],
				labelBBox: {
					x: 173,
					y: 464,
					width: 40,
					height: 25
				}
			}]
		},
		finding_frontend: {
			_type: "element",
			tags: null,
			links: null,
			_stage: "layouted",
			sourcePath: "platform.c4",
			description: null,
			title: "Finding 화면에서 API까지",
			id: "finding_frontend",
			autoLayout: {
				direction: "TB",
				nodeSep: 25,
				rankSep: 35
			},
			hash: "TGt3s8Tmd_ffRV7R_VykFHukDO2Yc5qiasC9itT6IwI",
			bounds: {
				x: 0,
				y: 0,
				width: 1104,
				height: 1881
			},
			nodes: [
				{
					id: "platform.platform_web",
					parent: null,
					level: 0,
					children: ["platform.platform_web.finding"],
					inEdges: [],
					outEdges: [
						"4pu2wk",
						"bvufmt",
						"cz2fnb",
						"c696tt"
					],
					title: "platform-web",
					modelRef: "platform.platform_web",
					shape: "browser",
					color: "trace-frontend",
					style: {
						border: "solid",
						opacity: 100,
						size: "sm",
						textSize: "lg",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "platform_web",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-web/src/menus.ts#L135-L147" }],
					kind: "container",
					depth: 2,
					x: 8,
					y: 8,
					width: 729,
					height: 1587,
					labelBBox: {
						x: 6,
						y: 0,
						width: 94,
						height: 15
					}
				},
				{
					id: "platform.platform_web.finding",
					parent: "platform.platform_web",
					level: 1,
					children: [
						"platform.platform_web.finding.finding_screen_route",
						"platform.platform_web.finding.feature_findings",
						"platform.platform_web.finding.findings_screen",
						"platform.platform_web.finding.finding_drawer",
						"platform.platform_web.finding.use_findings_pages",
						"platform.platform_web.finding.finding_detail_parts",
						"platform.platform_web.finding.use_finding_detail",
						"platform.platform_web.finding.full_finding_detail",
						"platform.platform_web.finding.detail_controller",
						"platform.platform_web.finding.owner_field",
						"platform.platform_web.finding.status_mutation"
					],
					inEdges: [],
					outEdges: [
						"4pu2wk",
						"bvufmt",
						"cz2fnb",
						"c696tt"
					],
					title: "Finding",
					modelRef: "platform.platform_web.finding",
					shape: "browser",
					color: "trace-frontend",
					style: {
						border: "solid",
						opacity: 100,
						size: "sm",
						textSize: "lg",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "finding",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/platform/findings/src/index.ts#L24-L41" }],
					kind: "component",
					depth: 1,
					x: 40,
					y: 61,
					width: 665,
					height: 1502,
					labelBBox: {
						x: 6,
						y: 0,
						width: 49,
						height: 15
					}
				},
				{
					id: "platform.platform_web.finding.finding_screen_route",
					parent: "platform.platform_web.finding",
					level: 2,
					children: [],
					inEdges: [],
					outEdges: ["a1z01z"],
					title: "/flow/findings",
					modelRef: "platform.platform_web.finding.finding_screen_route",
					shape: "browser",
					color: "trace-frontend",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "lg",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "finding_screen_route",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/platform/findings/src/index.ts#L24-L41" }],
					kind: "component",
					x: 292,
					y: 122,
					width: 240,
					height: 135,
					labelBBox: {
						x: 49,
						y: 52,
						width: 143,
						height: 28
					}
				},
				{
					id: "platform.platform_web.finding.feature_findings",
					parent: "platform.platform_web.finding",
					level: 2,
					children: [],
					inEdges: ["a1z01z"],
					outEdges: ["1xec8wi", "134t26y"],
					title: "FeatureFindings",
					modelRef: "platform.platform_web.finding.feature_findings",
					shape: "browser",
					color: "trace-frontend",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "lg",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "feature_findings",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/platform/findings/src/pages/FeatureFindings.tsx#L11-L20" }],
					kind: "component",
					x: 292,
					y: 318,
					width: 240,
					height: 135,
					labelBBox: {
						x: 31,
						y: 52,
						width: 177,
						height: 28
					}
				},
				{
					id: "platform.platform_web.finding.findings_screen",
					parent: "platform.platform_web.finding",
					level: 2,
					children: [],
					inEdges: ["1xec8wi"],
					outEdges: ["kfgd96"],
					title: "FindingsScreen",
					modelRef: "platform.platform_web.finding.findings_screen",
					shape: "browser",
					color: "trace-frontend",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "lg",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "findings_screen",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/packages/feature/screens/src/features/findings/routes/FindingsScreen.tsx#L211-L232" }],
					kind: "component",
					x: 425,
					y: 514,
					width: 240,
					height: 135,
					labelBBox: {
						x: 35,
						y: 52,
						width: 171,
						height: 28
					}
				},
				{
					id: "platform.platform_web.finding.finding_drawer",
					parent: "platform.platform_web.finding",
					level: 2,
					children: [],
					inEdges: ["134t26y"],
					outEdges: ["9ygwzb"],
					title: "FindingDetailDrawer",
					modelRef: "platform.platform_web.finding.finding_drawer",
					shape: "browser",
					color: "trace-frontend",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "md",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "finding_drawer",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/platform/findings/src/pages/FindingDrawer.tsx#L8-L13" }],
					kind: "component",
					x: 160,
					y: 514,
					width: 240,
					height: 135,
					labelBBox: {
						x: 27,
						y: 54,
						width: 185,
						height: 24
					}
				},
				{
					id: "platform.platform_web.finding.use_findings_pages",
					parent: "platform.platform_web.finding",
					level: 2,
					children: [],
					inEdges: ["kfgd96"],
					outEdges: ["4pu2wk"],
					title: "useFindingsPages",
					modelRef: "platform.platform_web.finding.use_findings_pages",
					shape: "browser",
					color: "trace-frontend",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "lg",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "use_findings_pages",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/packages/feature/screens/src/features/findings/hooks/useFindingsList.ts#L68-L82" }],
					kind: "component",
					x: 425,
					y: 710,
					width: 240,
					height: 135,
					labelBBox: {
						x: 19,
						y: 52,
						width: 201,
						height: 28
					}
				},
				{
					id: "platform.platform_web.finding.finding_detail_parts",
					parent: "platform.platform_web.finding",
					level: 2,
					children: [],
					inEdges: ["9ygwzb"],
					outEdges: ["3ltkp9", "449o2l"],
					title: "useFindingDetailParts",
					modelRef: "platform.platform_web.finding.finding_detail_parts",
					shape: "browser",
					color: "trace-frontend",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "md",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "finding_detail_parts",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/packages/feature/screens/src/features/findings/components/FindingDetail/FindingDetailParts.tsx#L92-L101" }],
					kind: "component",
					x: 160,
					y: 710,
					width: 240,
					height: 135,
					labelBBox: {
						x: 20,
						y: 54,
						width: 200,
						height: 24
					}
				},
				{
					id: "platform.platform_web.finding.use_finding_detail",
					parent: "platform.platform_web.finding",
					level: 2,
					children: [],
					inEdges: ["3ltkp9"],
					outEdges: ["bvufmt"],
					title: "useFindingDetail",
					modelRef: "platform.platform_web.finding.use_finding_detail",
					shape: "browser",
					color: "trace-frontend",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "lg",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "use_finding_detail",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/packages/feature/screens/src/features/findings/hooks/useFindingDetail.ts#L8-L20" }],
					kind: "component",
					x: 425,
					y: 906,
					width: 240,
					height: 135,
					labelBBox: {
						x: 29,
						y: 52,
						width: 183,
						height: 28
					}
				},
				{
					id: "platform.platform_web.finding.full_finding_detail",
					parent: "platform.platform_web.finding",
					level: 2,
					children: [],
					inEdges: ["449o2l"],
					outEdges: ["1t52z3z", "1ie5g1d"],
					title: "FullFindingDetail",
					modelRef: "platform.platform_web.finding.full_finding_detail",
					shape: "browser",
					color: "trace-frontend",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "lg",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "full_finding_detail",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/packages/feature/screens/src/features/findings/components/FindingDetail/FullFindingDetail.tsx#L55-L81" }],
					kind: "component",
					x: 160,
					y: 906,
					width: 240,
					height: 135,
					labelBBox: {
						x: 29,
						y: 52,
						width: 183,
						height: 28
					}
				},
				{
					id: "platform.platform_web.finding.detail_controller",
					parent: "platform.platform_web.finding",
					level: 2,
					children: [],
					inEdges: ["1t52z3z"],
					outEdges: ["j6mxuq"],
					title: "useFindingDetailController",
					modelRef: "platform.platform_web.finding.detail_controller",
					shape: "browser",
					color: "trace-frontend",
					style: {
						opacity: 15,
						size: "md",
						textSize: "md",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "detail_controller",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/packages/feature/screens/src/features/findings/components/FindingDetail/useFindingDetailController.ts#L137-L153" }],
					kind: "component",
					x: 80,
					y: 1102,
					width: 320,
					height: 180,
					labelBBox: {
						x: 40,
						y: 76,
						width: 240,
						height: 24
					}
				},
				{
					id: "platform.platform_web.finding.owner_field",
					parent: "platform.platform_web.finding",
					level: 2,
					children: [],
					inEdges: ["1ie5g1d"],
					outEdges: ["c696tt"],
					title: "FindingOwnerField",
					modelRef: "platform.platform_web.finding.owner_field",
					shape: "browser",
					color: "trace-frontend",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "lg",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "owner_field",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/packages/feature/screens/src/features/findings/components/FindingDetail/FindingOwnerField.tsx#L81-L91" }],
					kind: "component",
					x: 425,
					y: 1124,
					width: 240,
					height: 135,
					labelBBox: {
						x: 17,
						y: 52,
						width: 205,
						height: 28
					}
				},
				{
					id: "platform.platform_web.finding.status_mutation",
					parent: "platform.platform_web.finding",
					level: 2,
					children: [],
					inEdges: ["j6mxuq"],
					outEdges: ["cz2fnb"],
					title: "useFindingStatusMutation",
					modelRef: "platform.platform_web.finding.status_mutation",
					shape: "browser",
					color: "trace-frontend",
					style: {
						opacity: 15,
						size: "md",
						textSize: "md",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "status_mutation",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/packages/feature/screens/src/features/findings/hooks/useFindingStatusMutation.ts#L23-L31" }],
					kind: "component",
					x: 80,
					y: 1343,
					width: 320,
					height: 180,
					labelBBox: {
						x: 42,
						y: 76,
						width: 235,
						height: 24
					}
				},
				{
					id: "platform.platform_api",
					parent: null,
					level: 0,
					children: [
						"platform.platform_api.list_operation",
						"platform.platform_api.detail_operation",
						"platform.platform_api.patch_operation"
					],
					inEdges: [
						"4pu2wk",
						"bvufmt",
						"cz2fnb",
						"c696tt"
					],
					outEdges: [],
					title: "platform-api",
					modelRef: "platform.platform_api",
					shape: "component",
					color: "trace-api",
					style: {
						border: "dotted",
						opacity: 100,
						size: "sm",
						textSize: "lg",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "platform_api",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/server.ts#L747-L765" }],
					kind: "container",
					depth: 1,
					x: 216,
					y: 1636,
					width: 880,
					height: 237,
					labelBBox: {
						x: 6,
						y: 0,
						width: 87,
						height: 15
					}
				},
				{
					id: "platform.platform_api.list_operation",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: ["4pu2wk"],
					outEdges: [],
					title: "GET /findings",
					modelRef: "platform.platform_api.list_operation",
					shape: "component",
					color: "trace-api",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "lg",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "list_operation",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/routes.ts#L88-L129" }],
					kind: "component",
					x: 806,
					y: 1697,
					width: 250,
					height: 135,
					labelBBox: {
						x: 50,
						y: 52,
						width: 149,
						height: 28
					}
				},
				{
					id: "platform.platform_api.detail_operation",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: ["bvufmt"],
					outEdges: [],
					title: "GET /findings/:id",
					modelRef: "platform.platform_api.detail_operation",
					shape: "component",
					color: "trace-api",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "lg",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "detail_operation",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/routes.ts#L131-L155" }],
					kind: "component",
					x: 531,
					y: 1697,
					width: 250,
					height: 135,
					labelBBox: {
						x: 34,
						y: 52,
						width: 181,
						height: 28
					}
				},
				{
					id: "platform.platform_api.patch_operation",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: ["cz2fnb", "c696tt"],
					outEdges: [],
					title: "PATCH /findings/:id",
					modelRef: "platform.platform_api.patch_operation",
					shape: "component",
					color: "trace-api",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "md",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "patch_operation",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/routes.ts#L229-L265" }],
					kind: "component",
					x: 256,
					y: 1697,
					width: 250,
					height: 135,
					labelBBox: {
						x: 36,
						y: 54,
						width: 179,
						height: 24
					}
				}
			],
			edges: [
				{
					id: "a1z01z",
					parent: "platform.platform_web.finding",
					source: "platform.platform_web.finding.finding_screen_route",
					target: "platform.platform_web.finding.feature_findings",
					label: "렌더링",
					relations: ["gcwoaa"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[412, 257],
						[412, 274],
						[412, 291],
						[412, 308]
					],
					labelBBox: {
						x: 412,
						y: 276,
						width: 54,
						height: 25
					}
				},
				{
					id: "1xec8wi",
					parent: "platform.platform_web.finding",
					source: "platform.platform_web.finding.feature_findings",
					target: "platform.platform_web.finding.findings_screen",
					label: "렌더링",
					relations: ["hp9ag6"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[458, 453],
						[469, 470],
						[482, 489],
						[494, 506]
					],
					labelBBox: {
						x: 486,
						y: 472,
						width: 54,
						height: 25
					}
				},
				{
					id: "kfgd96",
					parent: "platform.platform_web.finding",
					source: "platform.platform_web.finding.findings_screen",
					target: "platform.platform_web.finding.use_findings_pages",
					label: "호출",
					relations: ["1kslyir"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[545, 649],
						[545, 666],
						[545, 683],
						[545, 700]
					],
					labelBBox: {
						x: 545,
						y: 668,
						width: 40,
						height: 25
					}
				},
				{
					id: "134t26y",
					parent: "platform.platform_web.finding",
					source: "platform.platform_web.finding.feature_findings",
					target: "platform.platform_web.finding.finding_drawer",
					label: "렌더링",
					relations: ["lacobx"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[367, 453],
						[355, 470],
						[343, 489],
						[331, 506]
					],
					labelBBox: {
						x: 354,
						y: 472,
						width: 54,
						height: 25
					}
				},
				{
					id: "9ygwzb",
					parent: "platform.platform_web.finding",
					source: "platform.platform_web.finding.finding_drawer",
					target: "platform.platform_web.finding.finding_detail_parts",
					label: "호출",
					relations: ["7kx9cf"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[280, 649],
						[280, 666],
						[280, 683],
						[280, 700]
					],
					labelBBox: {
						x: 280,
						y: 668,
						width: 40,
						height: 25
					}
				},
				{
					id: "3ltkp9",
					parent: "platform.platform_web.finding",
					source: "platform.platform_web.finding.finding_detail_parts",
					target: "platform.platform_web.finding.use_finding_detail",
					label: "호출",
					relations: ["uxuhzj"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[371, 845],
						[395, 863],
						[421, 882],
						[446, 900]
					],
					labelBBox: {
						x: 428,
						y: 864,
						width: 40,
						height: 25
					}
				},
				{
					id: "449o2l",
					parent: "platform.platform_web.finding",
					source: "platform.platform_web.finding.finding_detail_parts",
					target: "platform.platform_web.finding.full_finding_detail",
					label: "렌더링",
					relations: ["wojw8u"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[280, 845],
						[280, 862],
						[280, 879],
						[280, 896]
					],
					labelBBox: {
						x: 280,
						y: 864,
						width: 54,
						height: 25
					}
				},
				{
					id: "1t52z3z",
					parent: "platform.platform_web.finding",
					source: "platform.platform_web.finding.full_finding_detail",
					target: "platform.platform_web.finding.detail_controller",
					label: "호출",
					relations: ["1q0atvf"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[268, 1041],
						[265, 1058],
						[261, 1075],
						[258, 1093]
					],
					labelBBox: {
						x: 264,
						y: 1060,
						width: 40,
						height: 25
					}
				},
				{
					id: "j6mxuq",
					parent: "platform.platform_web.finding",
					source: "platform.platform_web.finding.detail_controller",
					target: "platform.platform_web.finding.status_mutation",
					label: "호출",
					relations: ["14gzkv8"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[240, 1282],
						[240, 1299],
						[240, 1316],
						[240, 1333]
					],
					labelBBox: {
						x: 240,
						y: 1301,
						width: 40,
						height: 25
					}
				},
				{
					id: "1ie5g1d",
					parent: "platform.platform_web.finding",
					source: "platform.platform_web.finding.full_finding_detail",
					target: "platform.platform_web.finding.owner_field",
					label: "렌더링",
					relations: ["wz6r3o"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[361, 1041],
						[391, 1066],
						[425, 1094],
						[456, 1118]
					],
					labelBBox: {
						x: 413,
						y: 1060,
						width: 54,
						height: 25
					}
				},
				{
					id: "4pu2wk",
					parent: null,
					source: "platform.platform_web.finding.use_findings_pages",
					target: "platform.platform_api.list_operation",
					label: "호출",
					relations: ["1331s37"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[665, 800],
						[758, 824],
						[872, 873],
						[872, 973],
						[872, 973],
						[872, 973],
						[872, 1434],
						[872, 1522],
						[893, 1621],
						[909, 1688]
					],
					labelBBox: {
						x: 872,
						y: 1180,
						width: 40,
						height: 25
					}
				},
				{
					id: "bvufmt",
					parent: null,
					source: "platform.platform_web.finding.use_finding_detail",
					target: "platform.platform_api.detail_operation",
					label: "호출",
					relations: ["dsok5i"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[635, 1041],
						[652, 1059],
						[668, 1080],
						[678, 1102],
						[762, 1300],
						[712, 1561],
						[679, 1688]
					],
					labelBBox: {
						x: 723,
						y: 1301,
						width: 40,
						height: 25
					}
				},
				{
					id: "cz2fnb",
					parent: null,
					source: "platform.platform_web.finding.status_mutation",
					target: "platform.platform_api.patch_operation",
					label: "호출",
					relations: ["1qrgdzr"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[278, 1523],
						[300, 1575],
						[327, 1639],
						[348, 1688]
					],
					labelBBox: {
						x: 319,
						y: 1604,
						width: 40,
						height: 25
					}
				},
				{
					id: "c696tt",
					parent: null,
					source: "platform.platform_web.finding.owner_field",
					target: "platform.platform_api.patch_operation",
					label: "호출",
					relations: ["1ypjaic"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[526, 1260],
						[495, 1366],
						[435, 1575],
						[403, 1688]
					],
					labelBBox: {
						x: 500,
						y: 1421,
						width: 40,
						height: 25
					}
				}
			]
		},
		finding_api_database: {
			_type: "element",
			tags: null,
			links: null,
			_stage: "layouted",
			sourcePath: "platform.c4",
			description: null,
			title: "Finding API에서 데이터베이스까지",
			id: "finding_api_database",
			autoLayout: {
				direction: "LR",
				nodeSep: 25,
				rankSep: 35
			},
			hash: "fLyIFjImz6K4HQChhDcaz2nw4sN8rKtZKJeMaxpk0Uc",
			bounds: {
				x: 0,
				y: 0,
				width: 2074,
				height: 2292
			},
			nodes: [
				{
					id: "platform.platform_api",
					parent: null,
					level: 0,
					children: [
						"platform.platform_api.list_handler",
						"platform.platform_api.detail_handler",
						"platform.platform_api.patch_handler",
						"platform.platform_api.highlight_query",
						"platform.platform_api.list_operation",
						"platform.platform_api.list_findings",
						"platform.platform_api.detail_operation",
						"platform.platform_api.get_finding",
						"platform.platform_api.patch_operation",
						"platform.platform_api.patch_finding",
						"platform.platform_api.list_findings_by_workspace",
						"platform.platform_api.count_list_rows",
						"platform.platform_api.find_by_id",
						"platform.platform_api.find_source_link",
						"platform.platform_api.lock_finding",
						"platform.platform_api.update_status",
						"platform.platform_api.insert_comment",
						"platform.platform_api.update_owner",
						"platform.platform_api.finding_auth",
						"platform.platform_api.lock_recovery",
						"platform.platform_api.validate_owner",
						"platform.platform_api.idempotency",
						"platform.platform_api.audit",
						"platform.platform_api.dynamic_sql",
						"platform.platform_api.execution_predicate",
						"platform.platform_api.list_system_candidates",
						"platform.platform_api.permission_check",
						"platform.platform_api.find_owner_team",
						"platform.platform_api.lock_owner_actor"
					],
					inEdges: [],
					outEdges: [
						"rxi573",
						"rfi336",
						"1vib003",
						"jeqlgt",
						"119vwuv",
						"nlmize",
						"1u0tl1t",
						"1hz3583",
						"sc26oo",
						"g9p6vh",
						"103ta1v",
						"18pbaid",
						"wdymdh",
						"1awwvrd",
						"vn7i5r",
						"6oktvz",
						"1ksoo2m"
					],
					title: "platform-api",
					modelRef: "platform.platform_api",
					shape: "component",
					color: "trace-api",
					style: {
						border: "dotted",
						opacity: 100,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "platform_api",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/server.ts#L747-L765" }],
					kind: "container",
					depth: 1,
					x: 8,
					y: 8,
					width: 1602,
					height: 2203,
					labelBBox: {
						x: 6,
						y: 0,
						width: 87,
						height: 15
					}
				},
				{
					id: "platform.platform_api.list_handler",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: [],
					outEdges: ["14bp04n", "1nbvfj8"],
					title: "GET /findings handler",
					modelRef: "platform.platform_api.list_handler",
					shape: "component",
					color: "trace-api",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "list_handler",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/routes.ts#L88-L129" }],
					kind: "component",
					x: 88,
					y: 310,
					width: 250,
					height: 135,
					labelBBox: {
						x: 46,
						y: 56,
						width: 159,
						height: 20
					}
				},
				{
					id: "platform.platform_api.detail_handler",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: [],
					outEdges: ["lw9r47", "jrmmsw"],
					title: "GET /findings/:id handler",
					modelRef: "platform.platform_api.detail_handler",
					shape: "component",
					color: "trace-api",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "detail_handler",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/routes.ts#L131-L155" }],
					kind: "component",
					x: 88,
					y: 1197,
					width: 250,
					height: 135,
					labelBBox: {
						x: 35,
						y: 56,
						width: 180,
						height: 20
					}
				},
				{
					id: "platform.platform_api.patch_handler",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: [],
					outEdges: ["18byvxj", "1woit13"],
					title: "PATCH /findings/:id handler",
					modelRef: "platform.platform_api.patch_handler",
					shape: "component",
					color: "trace-api",
					style: {
						opacity: 15,
						size: "md",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "patch_handler",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/routes.ts#L229-L265" }],
					kind: "component",
					x: 48,
					y: 949,
					width: 330,
					height: 180,
					labelBBox: {
						x: 64,
						y: 78,
						width: 201,
						height: 20
					}
				},
				{
					id: "platform.platform_api.highlight_query",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: [],
					outEdges: ["1ksoo2m"],
					title: "listEvidenceHighlightsByFinding",
					modelRef: "platform.platform_api.highlight_query",
					shape: "rectangle",
					color: "trace-backend",
					style: {
						opacity: 15,
						size: "md",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "highlight_query",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/routes.ts#L346-L370" }],
					kind: "component",
					x: 53,
					y: 1991,
					width: 320,
					height: 180,
					labelBBox: {
						x: 45,
						y: 78,
						width: 231,
						height: 20
					}
				},
				{
					id: "platform.platform_api.list_operation",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: ["14bp04n"],
					outEdges: [],
					title: "GET /findings",
					modelRef: "platform.platform_api.list_operation",
					shape: "component",
					color: "trace-api",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "list_operation",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/routes.ts#L88-L129" }],
					kind: "component",
					x: 454,
					y: 389,
					width: 250,
					height: 135,
					labelBBox: {
						x: 75,
						y: 56,
						width: 101,
						height: 20
					}
				},
				{
					id: "platform.platform_api.list_findings",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: ["1nbvfj8"],
					outEdges: [
						"1rsfies",
						"9k0ic9",
						"b6ztxv"
					],
					title: "listFindings",
					modelRef: "platform.platform_api.list_findings",
					shape: "rectangle",
					color: "trace-backend",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "list_findings",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/record.ts#L100-L126" }],
					kind: "component",
					x: 459,
					y: 229,
					width: 240,
					height: 135,
					labelBBox: {
						x: 78,
						y: 56,
						width: 84,
						height: 20
					}
				},
				{
					id: "platform.platform_api.detail_operation",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: ["lw9r47"],
					outEdges: [],
					title: "GET /findings/:id",
					modelRef: "platform.platform_api.detail_operation",
					shape: "component",
					color: "trace-api",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "detail_operation",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/routes.ts#L131-L155" }],
					kind: "component",
					x: 454,
					y: 1395,
					width: 250,
					height: 135,
					labelBBox: {
						x: 64,
						y: 56,
						width: 122,
						height: 20
					}
				},
				{
					id: "platform.platform_api.get_finding",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: ["jrmmsw"],
					outEdges: [
						"1gm2e51",
						"15utgf2",
						"er8vck"
					],
					title: "getFinding",
					modelRef: "platform.platform_api.get_finding",
					shape: "rectangle",
					color: "trace-backend",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "get_finding",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/record.ts#L65-L81" }],
					kind: "component",
					x: 459,
					y: 892,
					width: 240,
					height: 135,
					labelBBox: {
						x: 81,
						y: 56,
						width: 79,
						height: 20
					}
				},
				{
					id: "platform.platform_api.patch_operation",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: ["18byvxj"],
					outEdges: [],
					title: "PATCH /findings/:id",
					modelRef: "platform.platform_api.patch_operation",
					shape: "component",
					color: "trace-api",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "patch_operation",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/routes.ts#L229-L265" }],
					kind: "component",
					x: 454,
					y: 732,
					width: 250,
					height: 135,
					labelBBox: {
						x: 53,
						y: 56,
						width: 144,
						height: 20
					}
				},
				{
					id: "platform.platform_api.patch_finding",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: ["1woit13"],
					outEdges: [
						"wrqzal",
						"196yrc6",
						"b4q2tr",
						"2qy92c",
						"l7yp51",
						"htppbl",
						"6r77v0",
						"1memzah",
						"36ujnq",
						"1h2og9t",
						"17uqagj"
					],
					title: "patchFinding",
					modelRef: "platform.platform_api.patch_finding",
					shape: "rectangle",
					color: "trace-backend",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "patch_finding",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/record.ts#L168-L190" }],
					kind: "component",
					x: 459,
					y: 1235,
					width: 240,
					height: 135,
					labelBBox: {
						x: 72,
						y: 56,
						width: 96,
						height: 20
					}
				},
				{
					id: "platform.platform_api.list_findings_by_workspace",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: ["1rsfies"],
					outEdges: [
						"1t8cby3",
						"t8cbij",
						"119vwuv"
					],
					title: "listFindingsByWorkspace",
					modelRef: "platform.platform_api.list_findings_by_workspace",
					shape: "rectangle",
					color: "trace-backend",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "list_findings_by_workspace",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/repo-read.ts#L158-L186" }],
					kind: "component",
					x: 820,
					y: 69,
					width: 240,
					height: 135,
					labelBBox: {
						x: 29,
						y: 56,
						width: 183,
						height: 20
					}
				},
				{
					id: "platform.platform_api.count_list_rows",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: ["9k0ic9"],
					outEdges: [
						"lenzyu",
						"17gdmue",
						"nlmize"
					],
					title: "countListRows",
					modelRef: "platform.platform_api.count_list_rows",
					shape: "rectangle",
					color: "trace-backend",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "count_list_rows",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/repo-read.ts#L158-L186" }],
					kind: "component",
					x: 820,
					y: 229,
					width: 240,
					height: 135,
					labelBBox: {
						x: 66,
						y: 56,
						width: 108,
						height: 20
					}
				},
				{
					id: "platform.platform_api.find_by_id",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: ["1gm2e51", "wrqzal"],
					outEdges: ["1u0tl1t"],
					title: "findFindingById",
					modelRef: "platform.platform_api.find_by_id",
					shape: "rectangle",
					color: "trace-backend",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "find_by_id",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/repo-read.ts#L66-L82" }],
					kind: "component",
					x: 820,
					y: 709,
					width: 240,
					height: 135,
					labelBBox: {
						x: 63,
						y: 56,
						width: 114,
						height: 20
					}
				},
				{
					id: "platform.platform_api.find_source_link",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: ["15utgf2", "196yrc6"],
					outEdges: ["wdymdh"],
					title: "findCreatedFindingSourceLink",
					modelRef: "platform.platform_api.find_source_link",
					shape: "rectangle",
					color: "trace-backend",
					style: {
						opacity: 15,
						size: "md",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "find_source_link",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/repo-read.ts#L207-L231" }],
					kind: "component",
					x: 780,
					y: 870,
					width: 320,
					height: 180,
					labelBBox: {
						x: 51,
						y: 78,
						width: 219,
						height: 20
					}
				},
				{
					id: "platform.platform_api.lock_finding",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: ["b4q2tr"],
					outEdges: ["1hz3583"],
					title: "lockFindingById",
					modelRef: "platform.platform_api.lock_finding",
					shape: "rectangle",
					color: "trace-backend",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "lock_finding",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/repo.ts#L123-L139" }],
					kind: "component",
					x: 820,
					y: 1075,
					width: 240,
					height: 135,
					labelBBox: {
						x: 62,
						y: 56,
						width: 117,
						height: 20
					}
				},
				{
					id: "platform.platform_api.update_status",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: ["2qy92c"],
					outEdges: ["sc26oo"],
					title: "updateFindingStatus",
					modelRef: "platform.platform_api.update_status",
					shape: "rectangle",
					color: "trace-backend",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "update_status",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/repo.ts#L194-L245" }],
					kind: "component",
					x: 820,
					y: 1235,
					width: 240,
					height: 135,
					labelBBox: {
						x: 45,
						y: 56,
						width: 151,
						height: 20
					}
				},
				{
					id: "platform.platform_api.insert_comment",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: ["l7yp51"],
					outEdges: ["18pbaid"],
					title: "insertFindingComment",
					modelRef: "platform.platform_api.insert_comment",
					shape: "rectangle",
					color: "trace-backend",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "insert_comment",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/repo.ts#L194-L245" }],
					kind: "component",
					x: 820,
					y: 1395,
					width: 240,
					height: 135,
					labelBBox: {
						x: 38,
						y: 56,
						width: 165,
						height: 20
					}
				},
				{
					id: "platform.platform_api.update_owner",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: ["htppbl"],
					outEdges: ["g9p6vh"],
					title: "updateFindingOwner",
					modelRef: "platform.platform_api.update_owner",
					shape: "rectangle",
					color: "trace-backend",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "update_owner",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/repo.ts#L364-L381" }],
					kind: "component",
					x: 820,
					y: 1555,
					width: 240,
					height: 135,
					labelBBox: {
						x: 44,
						y: 56,
						width: 153,
						height: 20
					}
				},
				{
					id: "platform.platform_api.finding_auth",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: [
						"b6ztxv",
						"er8vck",
						"6r77v0"
					],
					outEdges: ["aqnz5l", "1gplbze"],
					title: "Finding authorization",
					modelRef: "platform.platform_api.finding_auth",
					shape: "rectangle",
					color: "trace-backend",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "finding_auth",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/authorization.ts#L18-L98" }],
					kind: "component",
					x: 820,
					y: 389,
					width: 240,
					height: 135,
					labelBBox: {
						x: 44,
						y: 56,
						width: 153,
						height: 20
					}
				},
				{
					id: "platform.platform_api.lock_recovery",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: ["1memzah"],
					outEdges: [],
					title: "lockRecoveryCommand",
					modelRef: "platform.platform_api.lock_recovery",
					shape: "rectangle",
					color: "trace-backend",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "lock_recovery",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/recovery-command-lock.ts#L4-L9" }],
					kind: "component",
					x: 820,
					y: 1715,
					width: 240,
					height: 135,
					labelBBox: {
						x: 33,
						y: 56,
						width: 174,
						height: 20
					}
				},
				{
					id: "platform.platform_api.validate_owner",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: ["36ujnq"],
					outEdges: ["1g2g7aj", "1xcrgib"],
					title: "validateOwner",
					modelRef: "platform.platform_api.validate_owner",
					shape: "rectangle",
					color: "trace-backend",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "validate_owner",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/record.ts#L214-L232" }],
					kind: "component",
					x: 820,
					y: 549,
					width: 240,
					height: 135,
					labelBBox: {
						x: 67,
						y: 56,
						width: 106,
						height: 20
					}
				},
				{
					id: "platform.platform_api.idempotency",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: ["1h2og9t"],
					outEdges: ["vn7i5r"],
					title: "runIdempotent",
					modelRef: "platform.platform_api.idempotency",
					shape: "rectangle",
					color: "trace-backend",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "idempotency",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/core/idempotency/idempotency-service.ts#L144-L175" }],
					kind: "component",
					x: 820,
					y: 1875,
					width: 240,
					height: 135,
					labelBBox: {
						x: 67,
						y: 56,
						width: 107,
						height: 20
					}
				},
				{
					id: "platform.platform_api.audit",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: ["17uqagj"],
					outEdges: ["6oktvz"],
					title: "auditService.record",
					modelRef: "platform.platform_api.audit",
					shape: "rectangle",
					color: "trace-backend",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "audit",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/core/audit/audit-service.ts#L43-L61" }],
					kind: "component",
					x: 820,
					y: 2035,
					width: 240,
					height: 135,
					labelBBox: {
						x: 49,
						y: 56,
						width: 142,
						height: 20
					}
				},
				{
					id: "platform.platform_api.dynamic_sql",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: ["1t8cby3", "lenzyu"],
					outEdges: [],
					title: "런타임 SQL 조합 (미추적)",
					modelRef: "platform.platform_api.dynamic_sql",
					shape: "bucket",
					color: "trace-untraced",
					style: {
						opacity: 15,
						size: "md",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "dynamic_sql",
						evidenceStatus: "unknown"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/repo-read.ts#L123-L156" }],
					kind: "component",
					x: 1250,
					y: 230,
					width: 320,
					height: 180,
					labelBBox: {
						x: 77,
						y: 78,
						width: 167,
						height: 20
					}
				},
				{
					id: "platform.platform_api.execution_predicate",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: ["t8cbij", "17gdmue"],
					outEdges: ["1awwvrd"],
					title: "findingExecutionPredicate",
					modelRef: "platform.platform_api.execution_predicate",
					shape: "rectangle",
					color: "trace-backend",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "execution_predicate",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/recovery-read.ts#L11-L13" }],
					kind: "component",
					x: 1290,
					y: 69,
					width: 240,
					height: 135,
					labelBBox: {
						x: 26,
						y: 56,
						width: 189,
						height: 20
					}
				},
				{
					id: "platform.platform_api.list_system_candidates",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: ["aqnz5l"],
					outEdges: ["103ta1v"],
					title: "listPrimaryManagedSystemIds",
					modelRef: "platform.platform_api.list_system_candidates",
					shape: "rectangle",
					color: "trace-backend",
					style: {
						opacity: 15,
						size: "md",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "list_system_candidates",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/findings/repo-read.ts#L188-L198" }],
					kind: "component",
					x: 1250,
					y: 435,
					width: 320,
					height: 180,
					labelBBox: {
						x: 50,
						y: 78,
						width: 220,
						height: 20
					}
				},
				{
					id: "platform.platform_api.permission_check",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: ["1gplbze"],
					outEdges: ["rxi573", "rfi336"],
					title: "CheckService.checkCapability",
					modelRef: "platform.platform_api.permission_check",
					shape: "rectangle",
					color: "trace-backend",
					style: {
						opacity: 15,
						size: "md",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "permission_check",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/permissions/check-service.ts#L171-L194" }],
					kind: "component",
					x: 1250,
					y: 640,
					width: 320,
					height: 180,
					labelBBox: {
						x: 51,
						y: 78,
						width: 219,
						height: 20
					}
				},
				{
					id: "platform.platform_api.find_owner_team",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: ["1g2g7aj"],
					outEdges: ["1vib003"],
					title: "findResponsibilityTeam",
					modelRef: "platform.platform_api.find_owner_team",
					shape: "rectangle",
					color: "trace-backend",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "find_owner_team",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/core/responsibility-read-projections.ts#L6-L13" }],
					kind: "component",
					x: 1290,
					y: 845,
					width: 240,
					height: 135,
					labelBBox: {
						x: 35,
						y: 56,
						width: 169,
						height: 20
					}
				},
				{
					id: "platform.platform_api.lock_owner_actor",
					parent: "platform.platform_api",
					level: 1,
					children: [],
					inEdges: ["1xcrgib"],
					outEdges: ["jeqlgt"],
					title: "lockWorkspaceActor",
					modelRef: "platform.platform_api.lock_owner_actor",
					shape: "rectangle",
					color: "trace-backend",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "lock_owner_actor",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/modules/auth/actor-lookup.ts#L64-L82" }],
					kind: "component",
					x: 1290,
					y: 1005,
					width: 240,
					height: 135,
					labelBBox: {
						x: 45,
						y: 56,
						width: 150,
						height: 20
					}
				},
				{
					id: "platform.postgresql",
					parent: null,
					level: 0,
					children: [
						"platform.postgresql.permission_grants",
						"platform.postgresql.permission_denies",
						"platform.postgresql.teams",
						"platform.postgresql.actors",
						"platform.postgresql.findings",
						"platform.postgresql.finding_comments",
						"platform.postgresql.entity_links_app",
						"platform.postgresql.idempotency_keys",
						"platform.postgresql.audit_log",
						"platform.postgresql.evidence_highlights"
					],
					inEdges: [
						"rxi573",
						"rfi336",
						"1vib003",
						"jeqlgt",
						"119vwuv",
						"nlmize",
						"1u0tl1t",
						"1hz3583",
						"sc26oo",
						"g9p6vh",
						"103ta1v",
						"18pbaid",
						"wdymdh",
						"1awwvrd",
						"vn7i5r",
						"6oktvz",
						"1ksoo2m"
					],
					outEdges: [],
					title: "PostgreSQL",
					modelRef: "platform.postgresql",
					shape: "storage",
					color: "trace-database",
					style: {
						border: "solid",
						opacity: 100,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "postgresql",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/client.ts#L51-L70" }],
					kind: "store",
					depth: 1,
					x: 1666,
					y: 472,
					width: 400,
					height: 1812,
					labelBBox: {
						x: 6,
						y: 0,
						width: 80,
						height: 15
					}
				},
				{
					id: "platform.postgresql.permission_grants",
					parent: "platform.postgresql",
					level: 1,
					children: [],
					inEdges: ["rxi573"],
					outEdges: [],
					title: "permission.permission_grants",
					modelRef: "platform.postgresql.permission_grants",
					shape: "storage",
					color: "trace-database",
					style: {
						opacity: 15,
						size: "md",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "permission_grants",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/permission.ts#L60-L72" }],
					kind: "object",
					x: 1706,
					y: 533,
					width: 320,
					height: 180,
					labelBBox: {
						x: 52,
						y: 78,
						width: 217,
						height: 20
					}
				},
				{
					id: "platform.postgresql.permission_denies",
					parent: "platform.postgresql",
					level: 1,
					children: [],
					inEdges: ["rfi336"],
					outEdges: [],
					title: "permission.permission_denies",
					modelRef: "platform.postgresql.permission_denies",
					shape: "storage",
					color: "trace-database",
					style: {
						opacity: 15,
						size: "md",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "permission_denies",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/permission.ts#L111-L125" }],
					kind: "object",
					x: 1706,
					y: 738,
					width: 320,
					height: 180,
					labelBBox: {
						x: 51,
						y: 78,
						width: 219,
						height: 20
					}
				},
				{
					id: "platform.postgresql.teams",
					parent: "platform.postgresql",
					level: 1,
					children: [],
					inEdges: ["1vib003"],
					outEdges: [],
					title: "core.teams",
					modelRef: "platform.postgresql.teams",
					shape: "storage",
					color: "trace-database",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "teams",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/core.ts#L373-L381" }],
					kind: "object",
					x: 1746,
					y: 943,
					width: 240,
					height: 135,
					labelBBox: {
						x: 79,
						y: 56,
						width: 83,
						height: 20
					}
				},
				{
					id: "platform.postgresql.actors",
					parent: "platform.postgresql",
					level: 1,
					children: [],
					inEdges: ["jeqlgt"],
					outEdges: [],
					title: "core.actors",
					modelRef: "platform.postgresql.actors",
					shape: "storage",
					color: "trace-database",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "actors",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/core.ts#L97-L105" }],
					kind: "object",
					x: 1746,
					y: 1263,
					width: 240,
					height: 135,
					labelBBox: {
						x: 79,
						y: 56,
						width: 83,
						height: 20
					}
				},
				{
					id: "platform.postgresql.findings",
					parent: "platform.postgresql",
					level: 1,
					children: [],
					inEdges: [
						"119vwuv",
						"nlmize",
						"1u0tl1t",
						"1hz3583",
						"sc26oo",
						"g9p6vh",
						"103ta1v"
					],
					outEdges: [],
					title: "finding.findings",
					modelRef: "platform.postgresql.findings",
					shape: "storage",
					color: "trace-database",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "findings",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/finding.ts#L15-L92" }],
					kind: "object",
					x: 1746,
					y: 1423,
					width: 240,
					height: 135,
					labelBBox: {
						x: 65,
						y: 56,
						width: 111,
						height: 20
					}
				},
				{
					id: "platform.postgresql.finding_comments",
					parent: "platform.postgresql",
					level: 1,
					children: [],
					inEdges: ["18pbaid"],
					outEdges: [],
					title: "finding.finding_comments",
					modelRef: "platform.postgresql.finding_comments",
					shape: "storage",
					color: "trace-database",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "finding_comments",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/finding.ts#L94-L132" }],
					kind: "object",
					x: 1746,
					y: 1583,
					width: 240,
					height: 135,
					labelBBox: {
						x: 27,
						y: 56,
						width: 185,
						height: 20
					}
				},
				{
					id: "platform.postgresql.entity_links_app",
					parent: "platform.postgresql",
					level: 1,
					children: [],
					inEdges: ["wdymdh", "1awwvrd"],
					outEdges: [],
					title: "core.entity_links_app",
					modelRef: "platform.postgresql.entity_links_app",
					shape: "storage",
					color: "trace-database",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "entity_links_app",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/migrations/0064_canonical_read_boundary.sql#L20-L35" }],
					kind: "object",
					x: 1746,
					y: 1103,
					width: 240,
					height: 135,
					labelBBox: {
						x: 43,
						y: 56,
						width: 154,
						height: 20
					}
				},
				{
					id: "platform.postgresql.idempotency_keys",
					parent: "platform.postgresql",
					level: 1,
					children: [],
					inEdges: ["vn7i5r"],
					outEdges: [],
					title: "core.idempotency_keys",
					modelRef: "platform.postgresql.idempotency_keys",
					shape: "storage",
					color: "trace-database",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "idempotency_keys",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/core.ts#L591-L602" }],
					kind: "object",
					x: 1746,
					y: 1743,
					width: 240,
					height: 135,
					labelBBox: {
						x: 34,
						y: 56,
						width: 172,
						height: 20
					}
				},
				{
					id: "platform.postgresql.audit_log",
					parent: "platform.postgresql",
					level: 1,
					children: [],
					inEdges: ["6oktvz"],
					outEdges: [],
					title: "core.audit_log",
					modelRef: "platform.postgresql.audit_log",
					shape: "storage",
					color: "trace-database",
					style: {
						opacity: 15,
						size: "sm",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "audit_log",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/core.ts#L249-L255" }],
					kind: "object",
					x: 1746,
					y: 1903,
					width: 240,
					height: 135,
					labelBBox: {
						x: 68,
						y: 56,
						width: 105,
						height: 20
					}
				},
				{
					id: "platform.postgresql.evidence_highlights",
					parent: "platform.postgresql",
					level: 1,
					children: [],
					inEdges: ["1ksoo2m"],
					outEdges: [],
					title: "finding.evidence_highlights",
					modelRef: "platform.postgresql.evidence_highlights",
					shape: "storage",
					color: "trace-database",
					style: {
						opacity: 15,
						size: "md",
						textSize: "sm",
						padding: "xs"
					},
					tags: [],
					metadata: {
						catalogId: "evidence_highlights",
						evidenceStatus: "verified"
					},
					links: [{ url: "https://github.com/hjung3113/analytics-platform/blob/5f443aeff4ab5bba800ba19374b51366f81b370d/apps/platform-api/src/db/schema/finding.ts#L134-L184" }],
					kind: "object",
					x: 1706,
					y: 2064,
					width: 320,
					height: 180,
					labelBBox: {
						x: 62,
						y: 78,
						width: 196,
						height: 20
					}
				}
			],
			edges: [
				{
					id: "14bp04n",
					parent: "platform.platform_api",
					source: "platform.platform_api.list_handler",
					target: "platform.platform_api.list_operation",
					label: "구현",
					relations: ["18cfw8f"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[338, 405],
						[372, 412],
						[409, 420],
						[444, 428]
					],
					labelBBox: {
						x: 396,
						y: 393,
						width: 40,
						height: 25
					}
				},
				{
					id: "lw9r47",
					parent: "platform.platform_api",
					source: "platform.platform_api.detail_handler",
					target: "platform.platform_api.detail_operation",
					label: "구현",
					relations: ["1xll0yt"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[338, 1332],
						[373, 1351],
						[410, 1372],
						[445, 1391]
					],
					labelBBox: {
						x: 396,
						y: 1340,
						width: 40,
						height: 25
					}
				},
				{
					id: "18byvxj",
					parent: "platform.platform_api",
					source: "platform.platform_api.patch_handler",
					target: "platform.platform_api.patch_operation",
					label: "구현",
					relations: ["1hf8c1s"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[349, 949],
						[383, 927],
						[420, 902],
						[454, 880],
						[458, 878],
						[461, 875],
						[465, 873]
					],
					labelBBox: {
						x: 396,
						y: 868,
						width: 40,
						height: 25
					}
				},
				{
					id: "1nbvfj8",
					parent: "platform.platform_api",
					source: "platform.platform_api.list_handler",
					target: "platform.platform_api.list_findings",
					label: "호출",
					relations: ["1d7owul"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[338, 350],
						[374, 342],
						[413, 334],
						[449, 326]
					],
					labelBBox: {
						x: 396,
						y: 306,
						width: 40,
						height: 25
					}
				},
				{
					id: "jrmmsw",
					parent: "platform.platform_api",
					source: "platform.platform_api.detail_handler",
					target: "platform.platform_api.get_finding",
					label: "호출",
					relations: ["bbe0s1"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[306, 1198],
						[330, 1180],
						[355, 1160],
						[378, 1141],
						[419, 1107],
						[463, 1068],
						[499, 1034]
					],
					labelBBox: {
						x: 396,
						y: 1068,
						width: 40,
						height: 25
					}
				},
				{
					id: "1woit13",
					parent: "platform.platform_api",
					source: "platform.platform_api.patch_handler",
					target: "platform.platform_api.patch_finding",
					label: "호출",
					relations: ["1tjsa35"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[338, 1129],
						[383, 1162],
						[434, 1198],
						[477, 1230]
					],
					labelBBox: {
						x: 396,
						y: 1147,
						width: 40,
						height: 25
					}
				},
				{
					id: "1rsfies",
					parent: "platform.platform_api",
					source: "platform.platform_api.list_findings",
					target: "platform.platform_api.list_findings_by_workspace",
					label: "호출",
					relations: ["1oez1w0"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[699, 244],
						[735, 228],
						[774, 210],
						[811, 194]
					],
					labelBBox: {
						x: 722,
						y: 193,
						width: 40,
						height: 25
					}
				},
				{
					id: "9k0ic9",
					parent: "platform.platform_api",
					source: "platform.platform_api.list_findings",
					target: "platform.platform_api.count_list_rows",
					label: "호출",
					relations: ["9o0fxu"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[699, 297],
						[734, 297],
						[774, 297],
						[810, 297]
					],
					labelBBox: {
						x: 722,
						y: 273,
						width: 40,
						height: 25
					}
				},
				{
					id: "1gm2e51",
					parent: "platform.platform_api",
					source: "platform.platform_api.get_finding",
					target: "platform.platform_api.find_by_id",
					label: "호출",
					relations: ["1uykqxh"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[694, 893],
						[698, 889],
						[701, 884],
						[704, 880],
						[723, 854],
						[698, 831],
						[722, 809],
						[746, 787],
						[778, 777],
						[810, 772]
					],
					labelBBox: {
						x: 722,
						y: 760,
						width: 40,
						height: 25
					}
				},
				{
					id: "wrqzal",
					parent: "platform.platform_api",
					source: "platform.platform_api.patch_finding",
					target: "platform.platform_api.find_by_id",
					label: "호출",
					relations: ["1rs1bmv"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[619, 1236],
						[673, 1145],
						[761, 994],
						[762, 991],
						[782, 934],
						[745, 906],
						[780, 857],
						[789, 845],
						[800, 835],
						[812, 826]
					],
					labelBBox: {
						x: 722,
						y: 967,
						width: 40,
						height: 25
					}
				},
				{
					id: "15utgf2",
					parent: "platform.platform_api",
					source: "platform.platform_api.get_finding",
					target: "platform.platform_api.find_source_link",
					label: "호출",
					relations: ["2lqr14"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[699, 960],
						[722, 960],
						[746, 960],
						[770, 960]
					],
					labelBBox: {
						x: 722,
						y: 936,
						width: 40,
						height: 25
					}
				},
				{
					id: "196yrc6",
					parent: "platform.platform_api",
					source: "platform.platform_api.patch_finding",
					target: "platform.platform_api.find_source_link",
					label: "호출",
					relations: ["1f1c885"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[639, 1236],
						[676, 1194],
						[723, 1139],
						[762, 1088],
						[771, 1077],
						[770, 1072],
						[780, 1063],
						[782, 1061],
						[785, 1059],
						[787, 1057]
					],
					labelBBox: {
						x: 722,
						y: 1064,
						width: 40,
						height: 25
					}
				},
				{
					id: "b4q2tr",
					parent: "platform.platform_api",
					source: "platform.platform_api.patch_finding",
					target: "platform.platform_api.lock_finding",
					label: "호출",
					relations: ["xmyzfu"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[699, 1250],
						[735, 1234],
						[774, 1216],
						[811, 1200]
					],
					labelBBox: {
						x: 722,
						y: 1199,
						width: 40,
						height: 25
					}
				},
				{
					id: "2qy92c",
					parent: "platform.platform_api",
					source: "platform.platform_api.patch_finding",
					target: "platform.platform_api.update_status",
					label: "호출",
					relations: ["kk3m12"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[699, 1303],
						[734, 1303],
						[774, 1303],
						[810, 1303]
					],
					labelBBox: {
						x: 722,
						y: 1279,
						width: 40,
						height: 25
					}
				},
				{
					id: "l7yp51",
					parent: "platform.platform_api",
					source: "platform.platform_api.patch_finding",
					target: "platform.platform_api.insert_comment",
					label: "호출",
					relations: ["2aqv9k"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[699, 1356],
						[735, 1372],
						[774, 1390],
						[811, 1406]
					],
					labelBBox: {
						x: 722,
						y: 1344,
						width: 40,
						height: 25
					}
				},
				{
					id: "htppbl",
					parent: "platform.platform_api",
					source: "platform.platform_api.patch_finding",
					target: "platform.platform_api.update_owner",
					label: "호출",
					relations: ["2hrk41"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[692, 1370],
						[696, 1374],
						[700, 1379],
						[704, 1383],
						[730, 1413],
						[753, 1515],
						[780, 1543],
						[789, 1553],
						[800, 1561],
						[811, 1569]
					],
					labelBBox: {
						x: 722,
						y: 1390,
						width: 40,
						height: 25
					}
				},
				{
					id: "b6ztxv",
					parent: "platform.platform_api",
					source: "platform.platform_api.list_findings",
					target: "platform.platform_api.finding_auth",
					label: "호출",
					relations: ["1300455"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[699, 350],
						[735, 366],
						[774, 384],
						[811, 400]
					],
					labelBBox: {
						x: 722,
						y: 338,
						width: 40,
						height: 25
					}
				},
				{
					id: "er8vck",
					parent: "platform.platform_api",
					source: "platform.platform_api.get_finding",
					target: "platform.platform_api.finding_auth",
					label: "호출",
					relations: ["1exn3v9"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[695, 893],
						[698, 889],
						[701, 884],
						[704, 880],
						[735, 832],
						[711, 809],
						[722, 754],
						[742, 656],
						[717, 614],
						[780, 537],
						[789, 526],
						[800, 516],
						[812, 508]
					],
					labelBBox: {
						x: 722,
						y: 539,
						width: 40,
						height: 25
					}
				},
				{
					id: "6r77v0",
					parent: "platform.platform_api",
					source: "platform.platform_api.patch_finding",
					target: "platform.platform_api.finding_auth",
					label: "호출",
					relations: ["14xvdlz"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[620, 1236],
						[648, 1184],
						[685, 1110],
						[704, 1040],
						[715, 1003],
						[702, 899],
						[722, 866],
						[733, 848],
						[751, 858],
						[762, 840],
						[796, 782],
						[743, 593],
						[780, 537],
						[788, 524],
						[799, 514],
						[812, 504]
					],
					labelBBox: {
						x: 722,
						y: 816,
						width: 40,
						height: 25
					}
				},
				{
					id: "aqnz5l",
					parent: "platform.platform_api",
					source: "platform.platform_api.finding_auth",
					target: "platform.platform_api.list_system_candidates",
					label: "호출",
					relations: ["lbr8fv"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[1060, 474],
						[1115, 482],
						[1181, 492],
						[1240, 500]
					],
					labelBBox: {
						x: 1155,
						y: 458,
						width: 40,
						height: 25
					}
				},
				{
					id: "1gplbze",
					parent: "platform.platform_api",
					source: "platform.platform_api.finding_auth",
					target: "platform.platform_api.permission_check",
					label: "호출",
					relations: ["ni21bd"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[1060, 515],
						[1074, 522],
						[1087, 530],
						[1100, 537],
						[1132, 555],
						[1197, 595],
						[1259, 635]
					],
					labelBBox: {
						x: 1155,
						y: 524,
						width: 40,
						height: 25
					}
				},
				{
					id: "rxi573",
					parent: null,
					source: "platform.platform_api.permission_check",
					target: "platform.postgresql.permission_grants",
					label: "읽기",
					relations: ["bwqwxv"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[1570, 693],
						[1610, 683],
						[1654, 673],
						[1695, 663]
					],
					labelBBox: {
						x: 1618,
						y: 649,
						width: 40,
						height: 25
					}
				},
				{
					id: "rfi336",
					parent: null,
					source: "platform.platform_api.permission_check",
					target: "platform.postgresql.permission_denies",
					label: "읽기",
					relations: ["19kjy6n"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[1570, 764],
						[1610, 773],
						[1654, 782],
						[1695, 791]
					],
					labelBBox: {
						x: 1618,
						y: 752,
						width: 40,
						height: 25
					}
				},
				{
					id: "1memzah",
					parent: "platform.platform_api",
					source: "platform.platform_api.patch_finding",
					target: "platform.platform_api.lock_recovery",
					label: "호출",
					relations: ["1ivw8oe"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[695, 1370],
						[698, 1374],
						[701, 1379],
						[704, 1383],
						[742, 1444],
						[706, 1473],
						[722, 1543],
						[739, 1617],
						[730, 1646],
						[780, 1703],
						[789, 1713],
						[800, 1722],
						[812, 1731]
					],
					labelBBox: {
						x: 722,
						y: 1519,
						width: 40,
						height: 25
					}
				},
				{
					id: "36ujnq",
					parent: "platform.platform_api",
					source: "platform.platform_api.patch_finding",
					target: "platform.platform_api.validate_owner",
					label: "호출",
					relations: ["1xk675t"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[618, 1236],
						[646, 1184],
						[683, 1109],
						[704, 1040],
						[719, 992],
						[698, 973],
						[722, 929],
						[734, 908],
						[751, 914],
						[762, 893],
						[782, 854],
						[755, 733],
						[780, 697],
						[789, 685],
						[799, 674],
						[812, 665]
					],
					labelBBox: {
						x: 722,
						y: 869,
						width: 40,
						height: 25
					}
				},
				{
					id: "1g2g7aj",
					parent: "platform.platform_api",
					source: "platform.platform_api.validate_owner",
					target: "platform.platform_api.find_owner_team",
					label: "호출",
					relations: ["3goadp"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[1060, 672],
						[1074, 680],
						[1088, 688],
						[1100, 697],
						[1174, 748],
						[1176, 781],
						[1250, 832],
						[1260, 839],
						[1271, 845],
						[1281, 852]
					],
					labelBBox: {
						x: 1155,
						y: 687,
						width: 40,
						height: 25
					}
				},
				{
					id: "1xcrgib",
					parent: "platform.platform_api",
					source: "platform.platform_api.validate_owner",
					target: "platform.platform_api.lock_owner_actor",
					label: "호출",
					relations: ["134r3w2"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[1060, 660],
						[1076, 670],
						[1090, 682],
						[1100, 697],
						[1139, 752],
						[1090, 787],
						[1118, 848],
						[1154, 927],
						[1181, 940],
						[1250, 993],
						[1260, 1e3],
						[1271, 1008],
						[1281, 1014]
					],
					labelBBox: {
						x: 1155,
						y: 824,
						width: 40,
						height: 25
					}
				},
				{
					id: "1vib003",
					parent: null,
					source: "platform.platform_api.find_owner_team",
					target: "platform.postgresql.teams",
					label: "읽기",
					relations: ["135zc0y"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[1530, 939],
						[1593, 952],
						[1671, 969],
						[1735, 983]
					],
					labelBBox: {
						x: 1618,
						y: 935,
						width: 40,
						height: 25
					}
				},
				{
					id: "jeqlgt",
					parent: null,
					source: "platform.platform_api.lock_owner_actor",
					target: "platform.postgresql.actors",
					label: "읽기",
					relations: ["1j40cr1"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[1530, 1093],
						[1577, 1107],
						[1627, 1131],
						[1658, 1172],
						[1679, 1200],
						[1645, 1223],
						[1666, 1251],
						[1684, 1274],
						[1709, 1291],
						[1736, 1302]
					],
					labelBBox: {
						x: 1618,
						y: 1113,
						width: 40,
						height: 25
					}
				},
				{
					id: "1h2og9t",
					parent: "platform.platform_api",
					source: "platform.platform_api.patch_finding",
					target: "platform.platform_api.idempotency",
					label: "호출",
					relations: ["1mvtk11"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[695, 1370],
						[699, 1374],
						[702, 1379],
						[704, 1383],
						[741, 1446],
						[707, 1638],
						[722, 1709],
						[737, 1781],
						[731, 1809],
						[780, 1863],
						[789, 1873],
						[800, 1882],
						[812, 1890]
					],
					labelBBox: {
						x: 722,
						y: 1685,
						width: 40,
						height: 25
					}
				},
				{
					id: "17uqagj",
					parent: "platform.platform_api",
					source: "platform.platform_api.patch_finding",
					target: "platform.platform_api.audit",
					label: "호출",
					relations: ["1pq2w4f"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[695, 1370],
						[699, 1374],
						[702, 1379],
						[704, 1383],
						[731, 1430],
						[711, 1817],
						[722, 1870],
						[737, 1941],
						[731, 1969],
						[780, 2023],
						[789, 2033],
						[800, 2042],
						[812, 2050]
					],
					labelBBox: {
						x: 722,
						y: 1846,
						width: 40,
						height: 25
					}
				},
				{
					id: "1t8cby3",
					parent: "platform.platform_api",
					source: "platform.platform_api.list_findings_by_workspace",
					target: "platform.platform_api.dynamic_sql",
					label: "실행 SQL 미추적",
					relations: ["1yrhph9"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[1060, 166],
						[1113, 181],
						[1177, 200],
						[1232, 223],
						[1235, 224],
						[1238, 225],
						[1241, 227]
					],
					labelBBox: {
						x: 1118,
						y: 159,
						width: 114,
						height: 25
					}
				},
				{
					id: "lenzyu",
					parent: "platform.platform_api",
					source: "platform.platform_api.count_list_rows",
					target: "platform.platform_api.dynamic_sql",
					label: "실행 SQL 미추적",
					relations: ["1qh15hz"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[1060, 306],
						[1080, 307],
						[1099, 308],
						[1118, 309],
						[1158, 311],
						[1200, 313],
						[1240, 314]
					],
					labelBBox: {
						x: 1118,
						y: 285,
						width: 114,
						height: 25
					}
				},
				{
					id: "t8cbij",
					parent: "platform.platform_api",
					source: "platform.platform_api.list_findings_by_workspace",
					target: "platform.platform_api.execution_predicate",
					label: "의존",
					relations: ["1s3ohny"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[1060, 137],
						[1127, 137],
						[1211, 137],
						[1280, 137]
					],
					labelBBox: {
						x: 1155,
						y: 113,
						width: 40,
						height: 25
					}
				},
				{
					id: "17gdmue",
					parent: "platform.platform_api",
					source: "platform.platform_api.count_list_rows",
					target: "platform.platform_api.execution_predicate",
					label: "의존",
					relations: ["1o5h8x2"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[1060, 288],
						[1128, 281],
						[1205, 270],
						[1232, 250],
						[1246, 240],
						[1238, 229],
						[1250, 217],
						[1260, 208],
						[1270, 200],
						[1282, 192]
					],
					labelBBox: {
						x: 1155,
						y: 226,
						width: 40,
						height: 25
					}
				},
				{
					id: "119vwuv",
					parent: null,
					source: "platform.platform_api.list_findings_by_workspace",
					target: "platform.postgresql.findings",
					label: "읽기",
					relations: ["hirzir"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[1060, 178],
						[1076, 188],
						[1090, 201],
						[1100, 217],
						[1123, 253],
						[1105, 943],
						[1118, 984],
						[1150, 1083],
						[1161, 1123],
						[1250, 1178],
						[1388, 1263],
						[1478, 1133],
						[1610, 1225],
						[1648, 1251],
						[1645, 1273],
						[1658, 1317],
						[1664, 1337],
						[1654, 1394],
						[1666, 1411],
						[1684, 1434],
						[1709, 1451],
						[1736, 1463]
					],
					labelBBox: {
						x: 1390,
						y: 1154,
						width: 40,
						height: 25
					}
				},
				{
					id: "nlmize",
					parent: null,
					source: "platform.platform_api.count_list_rows",
					target: "platform.postgresql.findings",
					label: "읽기",
					relations: ["14s627x"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[1060, 338],
						[1076, 348],
						[1090, 361],
						[1100, 377],
						[1125, 416],
						[1090, 1173],
						[1118, 1210],
						[1254, 1385],
						[1423, 1175],
						[1610, 1295],
						[1644, 1317],
						[1643, 1334],
						[1658, 1371],
						[1665, 1388],
						[1655, 1397],
						[1666, 1411],
						[1684, 1433],
						[1709, 1449],
						[1736, 1460]
					],
					labelBBox: {
						x: 1390,
						y: 1231,
						width: 40,
						height: 25
					}
				},
				{
					id: "1u0tl1t",
					parent: null,
					source: "platform.platform_api.find_by_id",
					target: "platform.postgresql.findings",
					label: "읽기",
					relations: ["1kpnxme"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[1060, 818],
						[1076, 829],
						[1090, 841],
						[1100, 857],
						[1126, 897],
						[1089, 1248],
						[1118, 1285],
						[1156, 1333],
						[1190, 1310],
						[1250, 1322],
						[1408, 1355],
						[1460, 1310],
						[1610, 1370],
						[1639, 1382],
						[1639, 1396],
						[1666, 1411],
						[1688, 1423],
						[1712, 1434],
						[1736, 1445]
					],
					labelBBox: {
						x: 1390,
						y: 1298,
						width: 40,
						height: 25
					}
				},
				{
					id: "1hz3583",
					parent: null,
					source: "platform.platform_api.lock_finding",
					target: "platform.postgresql.findings",
					label: "읽기",
					relations: ["1en0bme"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[1060, 1185],
						[1076, 1195],
						[1090, 1208],
						[1100, 1223],
						[1145, 1289],
						[1074, 1335],
						[1118, 1401],
						[1155, 1457],
						[1185, 1456],
						[1250, 1474],
						[1413, 1518],
						[1609, 1515],
						[1735, 1505]
					],
					labelBBox: {
						x: 1390,
						y: 1450,
						width: 40,
						height: 25
					}
				},
				{
					id: "sc26oo",
					parent: null,
					source: "platform.platform_api.update_status",
					target: "platform.postgresql.findings",
					label: "쓰기",
					relations: ["y6kzg"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[1060, 1346],
						[1075, 1356],
						[1090, 1368],
						[1100, 1383],
						[1133, 1429],
						[1081, 1467],
						[1118, 1510],
						[1158, 1556],
						[1190, 1539],
						[1250, 1547],
						[1409, 1569],
						[1451, 1564],
						[1610, 1547],
						[1651, 1543],
						[1696, 1534],
						[1735, 1525]
					],
					labelBBox: {
						x: 1390,
						y: 1523,
						width: 40,
						height: 25
					}
				},
				{
					id: "g9p6vh",
					parent: null,
					source: "platform.platform_api.update_owner",
					target: "platform.postgresql.findings",
					label: "쓰기",
					relations: ["108avcf"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[1060, 1679],
						[1203, 1737],
						[1443, 1805],
						[1610, 1697],
						[1623, 1689],
						[1655, 1582],
						[1666, 1571],
						[1686, 1552],
						[1711, 1537],
						[1736, 1526]
					],
					labelBBox: {
						x: 1390,
						y: 1673,
						width: 40,
						height: 25
					}
				},
				{
					id: "103ta1v",
					parent: null,
					source: "platform.platform_api.list_system_candidates",
					target: "platform.postgresql.findings",
					label: "읽기",
					relations: ["1hbxmhs"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[1570, 569],
						[1605, 586],
						[1637, 609],
						[1658, 642],
						[1670, 660],
						[1654, 1393],
						[1666, 1411],
						[1683, 1435],
						[1708, 1452],
						[1736, 1464]
					],
					labelBBox: {
						x: 1618,
						y: 575,
						width: 40,
						height: 25
					}
				},
				{
					id: "18pbaid",
					parent: null,
					source: "platform.platform_api.insert_comment",
					target: "platform.postgresql.finding_comments",
					label: "쓰기",
					relations: ["1ofpm6u"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[1060, 1523],
						[1088, 1537],
						[1111, 1548],
						[1118, 1551],
						[1323, 1634],
						[1582, 1651],
						[1735, 1653]
					],
					labelBBox: {
						x: 1390,
						y: 1572,
						width: 40,
						height: 25
					}
				},
				{
					id: "wdymdh",
					parent: null,
					source: "platform.platform_api.find_source_link",
					target: "platform.postgresql.entity_links_app",
					label: "읽기",
					relations: ["1khv6zn"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[1091, 1050],
						[1095, 1054],
						[1097, 1058],
						[1100, 1063],
						[1133, 1120],
						[1077, 1309],
						[1118, 1360],
						[1156, 1407],
						[1190, 1389],
						[1250, 1397],
						[1409, 1419],
						[1478, 1488],
						[1610, 1397],
						[1667, 1358],
						[1617, 1301],
						[1666, 1251],
						[1686, 1231],
						[1710, 1216],
						[1736, 1205]
					],
					labelBBox: {
						x: 1390,
						y: 1373,
						width: 40,
						height: 25
					}
				},
				{
					id: "1awwvrd",
					parent: null,
					source: "platform.platform_api.execution_predicate",
					target: "platform.postgresql.entity_links_app",
					label: "읽기",
					relations: ["1jj8s23"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[1530, 162],
						[1560, 174],
						[1590, 191],
						[1610, 217],
						[1659, 279],
						[1652, 490],
						[1658, 568],
						[1659, 582],
						[1658, 1079],
						[1666, 1091],
						[1683, 1115],
						[1708, 1132],
						[1736, 1144]
					],
					labelBBox: {
						x: 1618,
						y: 205,
						width: 40,
						height: 25
					}
				},
				{
					id: "vn7i5r",
					parent: null,
					source: "platform.platform_api.idempotency",
					target: "platform.postgresql.idempotency_keys",
					label: "[...]",
					relations: ["xt14qp", "12i35ex"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[1060, 1926],
						[1234, 1901],
						[1555, 1855],
						[1735, 1830]
					],
					labelBBox: {
						x: 1394,
						y: 1825,
						width: 33,
						height: 25
					}
				},
				{
					id: "6oktvz",
					parent: null,
					source: "platform.platform_api.audit",
					target: "platform.postgresql.audit_log",
					label: "쓰기",
					relations: ["hhxgf4"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[1060, 2086],
						[1234, 2061],
						[1555, 2015],
						[1735, 1990]
					],
					labelBBox: {
						x: 1390,
						y: 1985,
						width: 40,
						height: 25
					}
				},
				{
					id: "1ksoo2m",
					parent: null,
					source: "platform.platform_api.highlight_query",
					target: "platform.postgresql.evidence_highlights",
					label: "읽기",
					relations: ["12lqvrz"],
					color: "gray",
					line: "dashed",
					head: "normal",
					points: [
						[373, 2171],
						[435, 2198],
						[508, 2221],
						[578, 2221],
						[578, 2221],
						[578, 2221],
						[1411, 2221],
						[1506, 2221],
						[1610, 2207],
						[1695, 2191]
					],
					labelBBox: {
						x: 920,
						y: 2197,
						width: 40,
						height: 25
					}
				}
			]
		}
	},
	deployments: {
		elements: {},
		relations: {}
	},
	imports: {},
	manualLayouts: {}
});
var { updateModel, $likec4model, useLikeC4Model, useLikeC4Views, useLikeC4View, isLikeC4ViewId } = createHooksForModel($likec4data);
// likec4:plugin/default/react.js
function ModelProvider({ children }) {
	const likec4model = useLikeC4Model();
	return jsx(LikeC4ModelProvider$1, {
		likec4model,
		children
	});
}
var LikeC4ModelProvider = ModelProvider;
function LikeC4View(props) {
	return jsx(LikeC4ModelProvider, { children: jsx(LikeC4View$1, {
		renderIcon: IconRenderer,
		...props
	}) });
}
function ReactLikeC4(props) {
	return jsx(LikeC4ModelProvider, { children: jsx(ReactLikeC4$1, {
		renderIcon: IconRenderer,
		...props
	}) });
}
// node_modules/likec4/__app__/codegen/react.mjs
var likec4model = $likec4model.get();
export { $likec4data, $likec4model, LikeC4ModelProvider, LikeC4View, ReactLikeC4, IconRenderer as RenderIcon, isLikeC4ViewId, likec4model, useLikeC4Model, useLikeC4View };
