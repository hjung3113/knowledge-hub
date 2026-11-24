/* prettier-ignore-start */
/* eslint-disable */

/******************************************************************************
 * This file was generated
 * DO NOT EDIT MANUALLY!
 ******************************************************************************/

import type { PropsWithChildren } from 'react'
import type { JSX } from 'react/jsx-runtime'
import type { LikeC4Model } from 'likec4/model'
import type { LayoutedView } from 'likec4/model'
import type {
  LikeC4ViewProps as GenericLikeC4ViewProps,
  ReactLikeC4Props as GenericReactLikeC4Props
} from 'likec4/react'

import type { Aux, SpecAux } from 'likec4/model';

export type $Specs = SpecAux<
  // Element kinds
  | "component"
  | "container"
  | "external"
  | "object"
  | "store"
  | "system",
  // Deployment kinds
  never,
  // Relationship kinds
  never,
  // Tags
  never,
  // Metadata keys
  | "catalogId"
  | "evidenceStatus"
>

export type $Aux = Aux<
  "layouted",
  // Elements
  | "analytics"
  | "platform"
  | "platform.platform_api"
  | "platform.platform_web"
  | "platform.postgresql"
  | "platform.storybook"
  | "platform.platform_api.audit"
  | "platform.platform_api.count_list_rows"
  | "platform.platform_api.detail_handler"
  | "platform.platform_api.detail_operation"
  | "platform.platform_api.dynamic_sql"
  | "platform.platform_api.execution_predicate"
  | "platform.platform_api.find_by_id"
  | "platform.platform_api.find_owner_team"
  | "platform.platform_api.find_source_link"
  | "platform.platform_api.finding_auth"
  | "platform.platform_api.finding_service"
  | "platform.platform_api.get_finding"
  | "platform.platform_api.highlight_query"
  | "platform.platform_api.idempotency"
  | "platform.platform_api.insert_comment"
  | "platform.platform_api.list_findings"
  | "platform.platform_api.list_findings_by_workspace"
  | "platform.platform_api.list_handler"
  | "platform.platform_api.list_operation"
  | "platform.platform_api.list_system_candidates"
  | "platform.platform_api.lock_finding"
  | "platform.platform_api.lock_owner_actor"
  | "platform.platform_api.lock_recovery"
  | "platform.platform_api.outcome_recovery"
  | "platform.platform_api.owner_recovery"
  | "platform.platform_api.patch_finding"
  | "platform.platform_api.patch_handler"
  | "platform.platform_api.patch_operation"
  | "platform.platform_api.permission_check"
  | "platform.platform_api.update_owner"
  | "platform.platform_api.update_status"
  | "platform.platform_api.validate_owner"
  | "platform.platform_web.finding"
  | "platform.postgresql.actors"
  | "platform.postgresql.analytics_areas"
  | "platform.postgresql.audit_log"
  | "platform.postgresql.entity_links"
  | "platform.postgresql.entity_links_app"
  | "platform.postgresql.evidence_highlights"
  | "platform.postgresql.excerpt_approvals"
  | "platform.postgresql.finding_comments"
  | "platform.postgresql.findings"
  | "platform.postgresql.idempotency_keys"
  | "platform.postgresql.managed_systems"
  | "platform.postgresql.milestones"
  | "platform.postgresql.outcome_history"
  | "platform.postgresql.outcome_identities"
  | "platform.postgresql.permission_denies"
  | "platform.postgresql.permission_grants"
  | "platform.postgresql.recovery_history"
  | "platform.postgresql.recovery_identities"
  | "platform.postgresql.teams"
  | "platform.postgresql.workspaces"
  | "platform.platform_web.finding.detail_controller"
  | "platform.platform_web.finding.detail_drawer"
  | "platform.platform_web.finding.feature_detail_drawer"
  | "platform.platform_web.finding.feature_findings"
  | "platform.platform_web.finding.finding_detail_parts"
  | "platform.platform_web.finding.finding_drawer"
  | "platform.platform_web.finding.finding_screen_route"
  | "platform.platform_web.finding.findings_screen"
  | "platform.platform_web.finding.full_finding_detail"
  | "platform.platform_web.finding.list_shell"
  | "platform.platform_web.finding.owner_field"
  | "platform.platform_web.finding.status_mutation"
  | "platform.platform_web.finding.use_finding_detail"
  | "platform.platform_web.finding.use_findings_pages",
  // Deployments
  never,
  // Views
  | "finding_api_database"
  | "finding_frontend"
  | "index"
  | "platform_containers"
  | "platform_context",
  // Project ID
  "default",
  $Specs
>

export type $ElementId = $Aux['ElementId']
export type $DeploymentId = $Aux['DeploymentId']
export type $ViewId = $Aux['ViewId']

export type $ElementKind = $Aux['ElementKind']
export type $RelationKind = $Aux['RelationKind']
export type $DeploymentKind = $Aux['DeploymentKind']
export type $Tag = $Aux['Tag']
export type $Tags = readonly $Aux['Tag'][]
export type $MetadataKey = $Aux['MetadataKey']


declare function isLikeC4ViewId(value: unknown): value is $ViewId;

declare const likec4model: LikeC4Model<$Aux>;
declare function useLikeC4Model(): LikeC4Model<$Aux>;
declare function useLikeC4View(viewId: $ViewId): LayoutedView<$Aux>;

declare function LikeC4ModelProvider(props: PropsWithChildren): JSX.Element;

type IconRendererProps = {
  node: {
    id: string
    title: string
    icon?: string | undefined
  }
}
declare function RenderIcon(props: IconRendererProps): JSX.Element;

type LikeC4ViewProps = GenericLikeC4ViewProps<$Aux>;
declare function LikeC4View({viewId, ...props}: LikeC4ViewProps): JSX.Element;

type ReactLikeC4Props = GenericReactLikeC4Props<$Aux>
declare function ReactLikeC4({viewId, ...props}: ReactLikeC4Props): JSX.Element;

export {
  type LikeC4ViewProps,
  type ReactLikeC4Props,
  isLikeC4ViewId,
  useLikeC4Model,
  useLikeC4View,
  likec4model,
  LikeC4ModelProvider,
  LikeC4View,
  RenderIcon,
  ReactLikeC4
}
/* prettier-ignore-end */
