#!/usr/bin/env node
/**
 * Parse component TypeScript files via git show using the pinned TypeScript
 * compiler parser only (no type-checking or code execution).
 */
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const tsPath = path.resolve(__dirname, '../../apps/docs/node_modules/typescript/lib/typescript.js');
const ts = require(tsPath);

function parseArgs(argv) {
  const args = {};
  for (let i = 0; i < argv.length; i += 1) {
    const key = argv[i];
    if (!key.startsWith('--') || i + 1 >= argv.length) {
      throw new Error(`Invalid argument: ${key}`);
    }
    args[key.slice(2)] = argv[i + 1];
    i += 1;
  }
  return args;
}

function lineNumber(sourceFile, node) {
  return sourceFile.getLineAndCharacterOfPosition(node.getStart(sourceFile)).line + 1;
}

function hasExportModifier(node) {
  return Array.isArray(node.modifiers) && node.modifiers.some((m) => m.kind === ts.SyntaxKind.ExportKeyword);
}

function hasDefaultModifier(node) {
  return Array.isArray(node.modifiers) && node.modifiers.some((m) => m.kind === ts.SyntaxKind.DefaultKeyword);
}

function unwrapComponentFunction(expr) {
  let current = expr;
  while (current && ts.isParenthesizedExpression(current)) {
    current = current.expression;
  }
  if (!current) return null;
  if (ts.isArrowFunction(current) || ts.isFunctionExpression(current)) {
    return current;
  }
  if (ts.isCallExpression(current) && current.arguments.length > 0) {
    const first = current.arguments[0];
    if (ts.isArrowFunction(first) || ts.isFunctionExpression(first)) {
      return first;
    }
    return unwrapComponentFunction(first);
  }
  return null;
}

function extractLiteralText(initializer, sourceFile) {
  if (!initializer) return undefined;
  if (ts.isStringLiteral(initializer) || ts.isNoSubstitutionTemplateLiteral(initializer)) {
    return JSON.stringify(initializer.text);
  }
  if (ts.isNumericLiteral(initializer)) {
    return initializer.text;
  }
  if (initializer.kind === ts.SyntaxKind.TrueKeyword) return 'true';
  if (initializer.kind === ts.SyntaxKind.FalseKeyword) return 'false';
  if (initializer.kind === ts.SyntaxKind.NullKeyword) return 'null';
  if (
    ts.isPrefixUnaryExpression(initializer)
    && (initializer.operator === ts.SyntaxKind.MinusToken || initializer.operator === ts.SyntaxKind.PlusToken)
    && ts.isNumericLiteral(initializer.operand)
  ) {
    return initializer.getText(sourceFile).trim();
  }
  return undefined;
}

function extractSignatureDefaults(fnNode, sourceFile) {
  const defaults = new Map();
  if (!fnNode || !Array.isArray(fnNode.parameters) || fnNode.parameters.length === 0) {
    return defaults;
  }
  const firstParam = fnNode.parameters[0];
  if (!ts.isObjectBindingPattern(firstParam.name)) {
    return defaults;
  }
  for (const element of firstParam.name.elements) {
    if (!ts.isBindingElement(element) || element.dotDotDotToken || !element.initializer) {
      continue;
    }
    const literal = extractLiteralText(element.initializer, sourceFile);
    if (literal === undefined) continue;
    let propName;
    if (element.propertyName) {
      if (ts.isIdentifier(element.propertyName) || ts.isStringLiteral(element.propertyName)) {
        propName = element.propertyName.text;
      }
    } else if (ts.isIdentifier(element.name)) {
      propName = element.name.text;
    }
    if (propName) {
      defaults.set(propName, literal);
    }
  }
  return defaults;
}

function findExportAndSignature(sourceFile, componentName) {
  let exportLine = null;
  let componentFn = null;
  const localFns = new Map();

  for (const stmt of sourceFile.statements) {
    if (ts.isFunctionDeclaration(stmt) && stmt.name) {
      localFns.set(stmt.name.text, stmt);
      if (stmt.name.text === componentName && hasExportModifier(stmt)) {
        exportLine = lineNumber(sourceFile, stmt);
        componentFn = stmt;
      }
    } else if (ts.isVariableStatement(stmt)) {
      const exported = hasExportModifier(stmt);
      for (const decl of stmt.declarationList.declarations) {
        if (!ts.isIdentifier(decl.name)) continue;
        const fn = unwrapComponentFunction(decl.initializer);
        if (fn) localFns.set(decl.name.text, fn);
        if (decl.name.text === componentName && exported) {
          exportLine = lineNumber(sourceFile, stmt);
          componentFn = fn;
        }
      }
    } else if (ts.isClassDeclaration(stmt) && stmt.name) {
      if (stmt.name.text === componentName && hasExportModifier(stmt)) {
        exportLine = lineNumber(sourceFile, stmt);
      }
    } else if (ts.isExportDeclaration(stmt) && stmt.exportClause && ts.isNamedExports(stmt.exportClause)) {
      for (const spec of stmt.exportClause.elements) {
        const exportedName = spec.name.text;
        const localName = (spec.propertyName ?? spec.name).text;
        if (exportedName === componentName) {
          exportLine = lineNumber(sourceFile, stmt);
          if (!componentFn && localFns.has(localName)) {
            componentFn = localFns.get(localName);
          }
        }
      }
    } else if (ts.isFunctionDeclaration(stmt) && hasExportModifier(stmt) && hasDefaultModifier(stmt) && componentName === 'default') {
      exportLine = lineNumber(sourceFile, stmt);
      componentFn = stmt;
    }
  }

  return { exportLine, componentFn };
}

function extractJsDoc(member) {
  const docs = ts.getJSDocCommentsAndTags(member).filter((node) => ts.isJSDoc(node));
  if (docs.length === 0) return undefined;
  const parts = [];
  for (const doc of docs) {
    const comment = typeof doc.comment === 'string'
      ? doc.comment
      : Array.isArray(doc.comment)
        ? doc.comment.map((part) => (typeof part.text === 'string' ? part.text : '')).join('')
        : '';
    const cleaned = comment
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter(Boolean)
      .join(' ');
    if (cleaned) parts.push(cleaned);
  }
  return parts.length > 0 ? parts.join(' ') : undefined;
}

function getPropertyName(nameNode) {
  if (ts.isIdentifier(nameNode) || ts.isStringLiteral(nameNode) || ts.isNumericLiteral(nameNode)) {
    return nameNode.text;
  }
  return null;
}

function unwrapType(typeNode) {
  while (typeNode && ts.isParenthesizedTypeNode(typeNode)) {
    typeNode = typeNode.type;
  }
  return typeNode;
}

function collectMembers(members, sourceFile, propBuckets) {
  for (const member of members) {
    if (!ts.isPropertySignature(member) && !ts.isMethodSignature(member)) {
      continue;
    }
    const name = getPropertyName(member.name);
    if (!name) continue;
    const line = lineNumber(sourceFile, member);
    const optional = Boolean(member.questionToken);
    let typeText = 'unknown';
    if (ts.isPropertySignature(member)) {
      typeText = member.type ? member.type.getText(sourceFile).trim() : 'unknown';
    } else if (ts.isMethodSignature(member)) {
      typeText = member.getText(sourceFile).trim();
    }
    const jsdoc = extractJsDoc(member);
    const typeNode = ts.isPropertySignature(member) ? unwrapType(member.type) : undefined;
    if (!propBuckets.has(name)) {
      propBuckets.set(name, []);
    }
    propBuckets.get(name).push({
      optional, type: typeText, line, jsdoc,
      literal: typeNode && ts.isLiteralTypeNode(typeNode) ? typeNode.getText(sourceFile) : undefined,
      forbidden: typeNode?.kind === ts.SyntaxKind.NeverKeyword,
    });
  }
}

function expandVariants(typeNode) {
  const node = unwrapType(typeNode);
  if (ts.isUnionTypeNode(node)) {
    return node.types.flatMap((branch) => expandVariants(branch).map((variant) => ({
      parts: variant.parts,
      branch: variant.branch ?? branch,
    })));
  }
  if (ts.isIntersectionTypeNode(node)) {
    let variants = [{ parts: [], branch: null }];
    for (const child of node.types) {
      const alternatives = expandVariants(child);
      variants = variants.flatMap((left) => alternatives.map((right) => ({
        parts: [...left.parts, ...right.parts],
        branch: left.branch ?? right.branch,
      })));
    }
    return variants;
  }
  return [{ parts: [node], branch: null }];
}

function variantLabels(variantBuckets) {
  const discriminants = [...variantBuckets[0].keys()].filter((name) => {
    const literals = variantBuckets.map((bucket) => bucket.get(name)?.[0].literal);
    return literals.every((literal) => literal !== undefined) && new Set(literals).size > 1;
  });
  return variantBuckets.map((bucket) =>
    discriminants.map((name) => {
      const [member] = bucket.get(name);
      return `${name}${member.optional ? '?' : ''}: ${member.literal}`;
    }).join(', '));
}

function variantStatus(declarations) {
  if (!declarations || declarations.some((member) => member.forbidden)) return 'forbidden';
  return declarations.every((member) => member.optional) ? 'optional' : 'required';
}

function variantPropEntries(name, buckets, variants) {
  const declarations = buckets.map((bucket) => bucket.get(name));
  const statuses = declarations.map(variantStatus);
  const signatures = declarations.map((members) =>
    JSON.stringify(members?.map(({ type, jsdoc }) => [type, jsdoc])));
  if (statuses.every((status) => status === statuses[0])
      && signatures.every((signature) => signature === signatures[0])) {
    return undefined;
  }
  return variants.map(({ label }, index) => ({
    label,
    status: statuses[index],
    line: declarations[index]?.[0].line ?? null,
  }));
}

function extractPropsFromType(sourceFile, propsTypeName) {
  let declaration = null;
  for (const stmt of sourceFile.statements) {
    if ((ts.isInterfaceDeclaration(stmt) || ts.isTypeAliasDeclaration(stmt)) && stmt.name.text === propsTypeName) {
      declaration = stmt;
      break;
    }
  }
  if (!declaration) {
    throw new Error(`Props type ${propsTypeName} not found in ${sourceFile.fileName}`);
  }

  const propBuckets = new Map();
  const inherited = [];
  let variantBuckets = [];
  let variants;

  if (ts.isInterfaceDeclaration(declaration)) {
    if (Array.isArray(declaration.heritageClauses)) {
      for (const clause of declaration.heritageClauses) {
        for (const expr of clause.types) {
          inherited.push(expr.getText(sourceFile).trim());
        }
      }
    }
    collectMembers(declaration.members, sourceFile, propBuckets);
  } else if (ts.isTypeAliasDeclaration(declaration)) {
    const branches = expandVariants(declaration.type);
    variantBuckets = branches.map(({ parts }) => {
      const bucket = new Map();
      for (const part of parts) {
        if (ts.isTypeLiteralNode(part)) {
          collectMembers(part.members, sourceFile, bucket);
        } else {
          inherited.push(part.getText(sourceFile).trim());
        }
      }
      for (const [name, members] of bucket) {
        propBuckets.set(name, [...(propBuckets.get(name) ?? []), ...members]);
      }
      return bucket;
    });
    if (branches.length > 1) {
      const labels = variantLabels(variantBuckets);
      variants = branches.map(({ branch }, index) => {
        const label = labels[index];
        return {
          label: label && labels.indexOf(label) === labels.lastIndexOf(label)
            ? label
            : [label, `#${index + 1}`].filter(Boolean).join(' '),
          line: lineNumber(sourceFile, branch),
        };
      });
    }
  }

  const props = [];
  for (const [name, declarations] of propBuckets) {
    const optional = declarations.some((member) => member.optional);
    const conditions = variants && variantPropEntries(name, variantBuckets, variants);
    const accepted = conditions ? declarations.filter((member) => !member.forbidden) : declarations;
    const uniqueTypes = new Set((accepted.length ? accepted : declarations).map((member) => member.type));
    const line = Math.min(...declarations.map((member) => member.line));
    const jsdoc = declarations.find((member) => member.jsdoc !== undefined)?.jsdoc;
    props.push({
      name,
      optional,
      type: [...uniqueTypes].join(' | '),
      line,
      ...(jsdoc !== undefined ? { jsdoc } : {}),
      ...(conditions ? { variants: conditions } : {}),
    });
  }

  const dedupInherited = [...new Set(inherited)];
  return { props, inherited: dedupInherited, variants };
}

export function extractComponentFromText(sourceText, componentSpec) {
  const sourceFile = ts.createSourceFile(
    componentSpec.source_path,
    sourceText,
    ts.ScriptTarget.Latest,
    true,
    componentSpec.source_path.endsWith('.tsx') ? ts.ScriptKind.TSX : ts.ScriptKind.TS,
  );
  const { exportLine, componentFn } = findExportAndSignature(sourceFile, componentSpec.name);
  if (exportLine === null) {
    throw new Error(`Export ${componentSpec.name} not found in ${componentSpec.source_path}`);
  }
  const defaults = extractSignatureDefaults(componentFn, sourceFile);
  const { props, inherited, variants } = extractPropsFromType(sourceFile, componentSpec.props_type);
  const mergedProps = props.map((prop) => {
    const defVal = defaults.get(prop.name);
    return {
      ...prop,
      ...(defVal !== undefined ? { default: defVal } : {}),
    };
  });
  return {
    name: componentSpec.name,
    package: componentSpec.package,
    source_path: componentSpec.source_path,
    props_type: componentSpec.props_type,
    export_line: exportLine,
    inherited,
    ...(variants ? { variants } : {}),
    props: mergedProps,
  };
}

function main() {
  const args = parseArgs(process.argv.slice(2));
  if (!args.spec || !args['repo-dir'] || !args.revision) {
    throw new Error('Usage: _component_props.mjs --spec <file> --repo-dir <dir> --revision <sha>');
  }
  const spec = JSON.parse(readFileSync(args.spec, 'utf8'));
  const results = [];
  for (const comp of spec.components) {
    const sourceText = execFileSync(
      'git',
      ['-C', args['repo-dir'], 'show', `${args.revision}:${comp.source_path}`],
      { encoding: 'utf8', maxBuffer: 16 * 1024 * 1024 },
    );
    results.push(extractComponentFromText(sourceText, comp));
  }
  process.stdout.write(`${JSON.stringify({ components: results })}\n`);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main();
}
