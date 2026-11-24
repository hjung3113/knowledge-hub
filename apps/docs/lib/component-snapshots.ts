import { existsSync, readFileSync } from 'node:fs';
import path from 'node:path';

interface ComponentPropVariant {
  label: string;
  status: 'required' | 'optional' | 'forbidden';
  line: number | null;
}

export interface ComponentPropEntry {
  component: string;
  prop: string;
  optional: boolean;
  type: string;
  line: number;
  locator: string;
  default?: string;
  jsdoc?: string;
  variants?: ComponentPropVariant[];
}

export interface ComponentMetaEntry {
  name: string;
  package: string;
  source_path: string;
  blob_id: string;
  props_type: string;
  export_line: number;
  inherited: string[];
  variants?: { label: string; line: number }[];
}

export interface ComponentPropsSnapshot {
  snapshot: {
    kind: string;
    repository: string;
    revision: string;
    locator: string;
    extraction: string;
    component_count: number;
    entry_count: number;
  };
  components: ComponentMetaEntry[];
  props: ComponentPropEntry[];
}

export interface StorybookEntry {
  id: string;
  type: 'docs' | 'story';
  title: string;
}

export interface StorybookIndexSnapshot {
  snapshot: {
    kind: string;
    repository: string;
    revision: string;
    observed_revision?: string;
    locator: string;
    entry_count: number;
  };
  entries: StorybookEntry[];
}

function resolveSnapshotDir(): string {
  for (const candidate of [
    path.resolve(process.cwd(), '../../atlas/snapshots/analytics-platform'),
    path.resolve(process.cwd(), 'atlas/snapshots/analytics-platform'),
  ]) {
    if (existsSync(path.join(candidate, 'component-props.json'))) {
      return candidate;
    }
  }
  throw new Error('Could not locate atlas/snapshots/analytics-platform');
}

function readSnapshotJson<T>(filename: string): T {
  const filePath = path.join(resolveSnapshotDir(), filename);
  return JSON.parse(readFileSync(filePath, 'utf8')) as T;
}

let cachedComponentProps: ComponentPropsSnapshot | undefined;
let cachedStorybookIndex: StorybookIndexSnapshot | undefined;

function loadComponentPropsSnapshot(): ComponentPropsSnapshot {
  if (!cachedComponentProps) {
    cachedComponentProps = readSnapshotJson<ComponentPropsSnapshot>('component-props.json');
  }
  return cachedComponentProps;
}

function loadStorybookIndexSnapshot(): StorybookIndexSnapshot {
  if (!cachedStorybookIndex) {
    cachedStorybookIndex = readSnapshotJson<StorybookIndexSnapshot>('storybook-index.json');
  }
  return cachedStorybookIndex;
}

export function getComponentProps(componentName: string): {
  snapshot: ComponentPropsSnapshot['snapshot'];
  component: ComponentMetaEntry;
  props: ComponentPropEntry[];
} {
  const snapshotData = loadComponentPropsSnapshot();
  const component = snapshotData.components.find((item) => item.name === componentName);
  if (!component) {
    throw new Error(`PropsTable: component "${componentName}" is not in component-props.json`);
  }
  const props = snapshotData.props
    .filter((entry) => entry.component === componentName)
    .sort((a, b) => a.line - b.line || a.prop.localeCompare(b.prop));
  return {
    snapshot: snapshotData.snapshot,
    component,
    props,
  };
}

export function getStorybookEntries(title: string): {
  snapshot: StorybookIndexSnapshot['snapshot'];
  docs: StorybookEntry[];
  stories: StorybookEntry[];
} {
  const snapshotData = loadStorybookIndexSnapshot();
  const matches = snapshotData.entries.filter((entry) => entry.title === title);
  if (matches.length === 0) {
    throw new Error(`StoryList: title "${title}" is not in storybook-index.json`);
  }
  return {
    snapshot: snapshotData.snapshot,
    docs: matches.filter((entry) => entry.type === 'docs'),
    stories: matches.filter((entry) => entry.type === 'story'),
  };
}
