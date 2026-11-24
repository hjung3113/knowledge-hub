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
    if (!propBuckets.has(name)) {
      propBuckets.set(name, []);
    }
    propBuckets.get(name).push({ name, optional, type: typeText, line, jsdoc });
  }
}

function walkTypeNode(typeNode, sourceFile, propBuckets, inherited) {
  if (!typeNode) return;
  if (ts.isParenthesizedTypeNode(typeNode)) {
    walkTypeNode(typeNode.type, sourceFile, propBuckets, inherited);
    return;
  }
  if (ts.isTypeLiteralNode(typeNode)) {
    collectMembers(typeNode.members, sourceFile, propBuckets);
    return;
  }
  if (ts.isIntersectionTypeNode(typeNode)) {
    for (const child of typeNode.types) {
      walkTypeNode(child, sourceFile, propBuckets, inherited);
    }
    return;
  }
  if (ts.isUnionTypeNode(typeNode)) {
    for (const branch of typeNode.types) {
      walkTypeNode(branch, sourceFile, propBuckets, inherited);
    }
    return;
  }
  inherited.push(typeNode.getText(sourceFile).trim());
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
    walkTypeNode(declaration.type, sourceFile, propBuckets, inherited);
  }

  const props = [];
  for (const [name, variants] of propBuckets.entries()) {
    const optional = variants.some((v) => v.optional);
    const uniqueTypes = [];
    for (const v of variants) {
      if (!uniqueTypes.includes(v.type)) uniqueTypes.push(v.type);
    }
    const line = Math.min(...variants.map((v) => v.line));
    const jsdoc = variants.find((v) => v.jsdoc !== undefined)?.jsdoc;
    props.push({
      name,
      optional,
      type: uniqueTypes.join(' | '),
      line,
      ...(jsdoc !== undefined ? { jsdoc } : {}),
    });
  }

  const dedupInherited = [...new Set(inherited)];
  return { props, inherited: dedupInherited };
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
  const { props, inherited } = extractPropsFromType(sourceFile, componentSpec.props_type);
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
