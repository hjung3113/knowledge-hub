// Interpret a bounded subset of pinned TypeScript syntax. The compiler binds
// identifiers and parses offsets; this collector never emits or runs source code.
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const ts = require('../../apps/docs/node_modules/typescript/lib/typescript.js');
const DATA = Symbol('runtime data');
const OPAQUE = Symbol('unresolved value');
const DB = Symbol('Drizzle database or transaction');
const FASTIFY = Symbol('Fastify instance');
const TRUTHY_DATA = Symbol('truthy runtime data');
const FALSY_DATA = Symbol('falsy runtime data');
const isRuntime = (value) => value === DATA || value === TRUTHY_DATA || value === FALSY_DATA;
const SERVER = 'apps/platform-api/src/server.ts';
const ENTRY = 'apps/platform-api/src/index.ts';
const CONTRACTS = 'packages/sdk/contract-schemas/src/index.ts';
const METHODS = new Set(['get', 'post', 'put', 'patch', 'delete', 'head', 'options', 'route']);
const ARRAY_CALLBACKS = new Set(['map', 'flatMap', 'forEach', 'filter', 'some', 'every', 'find']);
const SELECT = new Set(['select', 'selectDistinct', 'selectDistinctOn']);
const WRITES = new Set(['insert', 'update', 'delete']);
const JOINS = new Set(['innerJoin', 'leftJoin', 'rightJoin', 'fullJoin', 'crossJoin']);
const QUERY_MODIFIERS = new Set([
  'where', 'having', 'groupBy', 'orderBy', 'limit', 'offset', 'for', 'returning',
  'onConflictDoNothing', 'onConflictDoUpdate', '$dynamic',
]);
const PROMISE_CONSUMERS = new Set(['all', 'allSettled', 'race', 'any']);
const MENU_PORTS = new Set(['/api/v1/menu-query', '/api/v1/menu-action']);
const alternatives = (value) => value?.choice ?? [value];
const truth = (value) => {
  if (value?.choice) {
    const outcomes = new Set(value.choice.map(truth));
    if (outcomes.size === 1) return outcomes.values().next().value;
    return outcomes.has(OPAQUE) ? OPAQUE : DATA;
  }
  if (value === DATA || value === OPAQUE) return value;
  return value !== FALSY_DATA && Boolean(value);
};
const choice = (values) => {
  const unique = [...new Set(values.flatMap(alternatives))];
  return unique.length === 1 ? unique[0] : unique.length ? { choice: unique } : OPAQUE;
};
const ARRAY_CHOICE_LIMIT = 8;

const nameOf = (node) => node && (ts.isIdentifier(node) || ts.isStringLiteralLike(node)
  || ts.isNumericLiteral(node)) ? node.text : undefined;

function location(node, start = node.getStart(node.getSourceFile())) {
  const file = node.getSourceFile();
  return {
    path: file.fileName,
    line: file.getLineAndCharacterOfPosition(start).line + 1,
    end_line: file.getLineAndCharacterOfPosition(node.end - 1).line + 1,
  };
}

function unwrapped(node) {
  while (node && (ts.isParenthesizedExpression(node) || ts.isAsExpression(node)
    || ts.isTypeAssertionExpression(node) || ts.isSatisfiesExpression(node)
    || ts.isNonNullExpression(node))) node = node.expression;
  return node;
}

function writeTarget(node) {
  if (ts.isBinaryExpression(node) && node.operatorToken.kind >= ts.SyntaxKind.FirstAssignment
    && node.operatorToken.kind <= ts.SyntaxKind.LastAssignment) return node.left;
  if (ts.isDeleteExpression(node)) return node.expression;
  if ((ts.isPrefixUnaryExpression(node) || ts.isPostfixUnaryExpression(node))
    && [ts.SyntaxKind.PlusPlusToken, ts.SyntaxKind.MinusMinusToken].includes(node.operator)) return node.operand;
  return undefined;
}

function bindingRoot(target) {
  let node = unwrapped(target);
  while (ts.isPropertyAccessExpression(node) || ts.isElementAccessExpression(node)) node = unwrapped(node.expression);
  return ts.isIdentifier(node) ? node : undefined;
}

function relative(file, specifier) {
  return specifier.startsWith('.')
    ? path.posix.normalize(path.posix.join(path.posix.dirname(file), specifier.replace(/\.js$/, '')))
    : undefined;
}

class Bindings {
  constructor(files, tables) {
    this.files = new Map(Object.entries(files).map(([file, raw]) =>
      [file, ts.createSourceFile(file, raw, ts.ScriptTarget.Latest, true)]));
    this.tables = new Map(tables.map(([file, name, key]) => [file + ':' + name, { table: key }]));
    const program = ts.createProgram([...this.files.keys()], { noLib: true, noResolve: true }, {
      getSourceFile: (file) => this.files.get(file),
      fileExists: (file) => this.files.has(file),
      readFile: (file) => files[file],
      getCurrentDirectory: () => '',
      getDefaultLibFileName: () => '',
      getCanonicalFileName: (file) => file,
      getNewLine: () => '\n',
      useCaseSensitiveFileNames: () => true,
    });
    this.checker = program.getTypeChecker();
    this.registrations = new Map();
    this.mountCalls = new Map();
    this.writes = new Map();
    this.commandSchemas = new Map();
    for (const [file, source] of this.files) {
      const registrations = [];
      const visit = (node, owner) => {
        if (ts.isFunctionLike(node)) owner = node;
        if (ts.isCallExpression(node) && ts.isPropertyAccessExpression(node.expression)) {
          const method = node.expression.name.text;
          if (METHODS.has(method)) registrations.push(node);
          if (owner && method === 'register') {
            if (!this.mountCalls.has(owner)) this.mountCalls.set(owner, []);
            this.mountCalls.get(owner).push(node);
          }
        }
        const target = writeTarget(node);
        if (target) {
          const root = bindingRoot(target);
          if (root) {
            const symbol = this.symbol(root);
            if (!this.writes.has(symbol)) this.writes.set(symbol, []);
            this.writes.get(symbol).push({ node, owner });
          }
        }
        ts.forEachChild(node, (child) => visit(child, owner));
      };
      visit(source, undefined);
      this.registrations.set(file, registrations);
    }
  }

  symbol(node) {
    return ts.isShorthandPropertyAssignment(node.parent)
      ? this.checker.getShorthandAssignmentValueSymbol(node.parent)
      : this.checker.getSymbolAtLocation(node);
  }

  target(source, specifier) {
    const base = relative(source.fileName, specifier);
    if (!base) return undefined;
    return [base, base + '.ts', base + '/index.ts'].find((file) => this.files.has(file)) ?? base + '.ts';
  }

  exported(file, name, seen = new Set()) {
    if (this.tables.has(file + ':' + name)) return this.tables.get(file + ':' + name);
    if (seen.has(file)) return undefined;
    const source = this.files.get(file);
    if (!source) return undefined;
    const next = new Set([...seen, file]);
    for (const statement of source.statements) {
      if (!ts.isExportDeclaration(statement)) continue;
      const target = statement.moduleSpecifier && this.target(source, statement.moduleSpecifier.text);
      if (statement.exportClause && ts.isNamedExports(statement.exportClause)) {
        const match = statement.exportClause.elements.find((entry) => entry.name.text === name);
        if (match && !match.isTypeOnly) {
          return target ? this.exported(target, (match.propertyName ?? match.name).text, next)
            : this.checker.getExportSpecifierLocalTargetSymbol(match)?.declarations?.[0];
        }
      } else if (target && !statement.exportClause) {
        const result = this.exported(target, name, next);
        if (result) return result;
      }
    }
    const module = this.checker.getSymbolAtLocation(source);
    return module && this.checker.getExportsOfModule(module).find((symbol) => symbol.name === name)
      ?.declarations?.[0];
  }

  commandVariants(receiver) {
    if (!ts.isIdentifier(receiver)) return undefined;
    const imported = this.symbol(receiver)?.declarations?.[0];
    if (!imported || !ts.isImportSpecifier(imported) || imported.isTypeOnly
      || imported.parent.parent.isTypeOnly
      || imported.parent.parent.parent.moduleSpecifier.text !== '@ap/contract-schemas') return undefined;
    const name = (imported.propertyName ?? imported.name).text;
    if (!this.commandSchemas.has(name)) {
      const schema = this.exported(CONTRACTS, name);
      const variants = schema && ts.isVariableDeclaration(schema)
        ? this.commandUnion(schema.initializer) : [];
      this.commandSchemas.set(name, variants.length ? [...new Set(variants)] : undefined);
    }
    return this.commandSchemas.get(name);
  }

  staticExpression(expression, args = new Map()) {
    const node = unwrapped(expression);
    if (!node || !ts.isIdentifier(node)) return node;
    const symbol = this.symbol(node);
    if (args.has(symbol)) return args.get(symbol);
    const declaration = symbol?.valueDeclaration;
    if (declaration && ts.isVariableDeclaration(declaration) && declaration.parent.flags & ts.NodeFlags.Const
      && !this.writes.has(symbol)) return unwrapped(declaration.initializer);
    return node;
  }

  zodMethod(callee) {
    if (!ts.isPropertyAccessExpression(callee) || !ts.isIdentifier(callee.expression)) return undefined;
    const imported = this.symbol(callee.expression)?.declarations?.[0];
    if (imported && ts.isImportSpecifier(imported) && (imported.propertyName ?? imported.name).text === 'z'
      && ['zod', 'zod/v4'].includes(imported.parent.parent.parent.moduleSpecifier.text)) return callee.name.text;
    return undefined;
  }

  zodInput(expression, depth = 0) {
    const node = unwrapped(expression);
    if (depth >= 12 || !node || !ts.isCallExpression(node)
      || !ts.isPropertyAccessExpression(node.expression)) return undefined;
    const callee = node.expression;
    if (this.zodMethod(callee) === 'unknown') return true;
    if (callee.name.text === 'refine' && this.zodInput(callee.expression, depth + 1)) return OPAQUE;
    return undefined;
  }

  commandUnion(expression, depth = 0) {
    const node = this.staticExpression(expression);
    if (!node || depth >= 12 || !ts.isCallExpression(node) || !ts.isPropertyAccessExpression(node.expression)) {
      return [];
    }
    const callee = node.expression;
    if (callee.name.text === 'pipe' && node.arguments.length === 1) {
      const input = this.zodInput(callee.expression);
      if (!input) return [];
      const variants = this.commandUnion(node.arguments[0], depth + 1);
      // A refinement may reject every input to the downstream union.
      return input === OPAQUE && variants.length ? [OPAQUE] : variants;
    }
    const method = this.zodMethod(callee);
    const [key, variants] = node.arguments;
    const list = this.staticExpression(method === 'union' ? key
      : method === 'discriminatedUnion' && key && ts.isStringLiteralLike(key) && key.text === 'op' ? variants : undefined);
    if (!list || !ts.isArrayLiteralExpression(list) || list.elements.length > 32) return [];
    return list.elements.map((variant) => this.commandOp(variant));
  }

  commandOp(expression, args = new Map(), depth = 0) {
    const node = this.staticExpression(expression, args);
    if (!node || depth >= 12 || !ts.isCallExpression(node)) return OPAQUE;
    const callee = node.expression;
    if (ts.isIdentifier(callee)) {
      const fn = this.staticExpression(callee);
      if (!ts.isArrowFunction(fn) || ts.isBlock(fn.body)) return OPAQUE;
      const params = new Map(fn.parameters.map((param, index) =>
        [this.symbol(param.name), this.staticExpression(node.arguments[index], args)]));
      return this.commandOp(fn.body, params, depth + 1);
    }
    if (!ts.isPropertyAccessExpression(callee)) return OPAQUE;
    if (!['object', 'strictObject'].includes(this.zodMethod(callee))) return OPAQUE;
    return this.literalOp(node.arguments[0], args, depth + 1);
  }

  literalOp(expression, args, depth) {
    const shape = this.staticExpression(expression, args);
    if (!shape || depth >= 12 || !ts.isObjectLiteralExpression(shape)) return OPAQUE;
    // Object spreads can override the discriminator. Inspect the last writer.
    for (const field of [...shape.properties].reverse()) {
      if (ts.isSpreadAssignment(field)) {
        const op = this.literalOp(field.expression, args, depth + 1);
        if (op !== undefined) return op;
        continue;
      }
      const key = nameOf(field.name);
      if (key === undefined) return OPAQUE;
      if (key !== 'op') continue;
      if (!ts.isPropertyAssignment(field)) return OPAQUE;
      const literal = this.staticExpression(field.initializer, args);
      if (!literal || !ts.isCallExpression(literal) || this.zodMethod(literal.expression) !== 'literal') return OPAQUE;
      const value = this.staticExpression(literal.arguments[0], args);
      return value && ts.isStringLiteralLike(value) ? value.text : OPAQUE;
    }
    return undefined;
  }
}

class RouteTrace {
  constructor(bindings) {
    this.bindings = bindings;
    this.operations = new Map();
    this.limits = new Set();
    this.active = new Set();
    this.invalidBindings = new Set();
    this.invalidObjects = new WeakSet();
    this.supersets = new WeakSet();
    this.setupCache = new Map();
    this.setupCached = new Set();
    this.overrunFiles = new Set();
    this.stepsExhausted = false;
    this.remaining = 16000;
    this.commandBudget = false;
  }

  limit(reason) {
    this.limits.add(reason);
    return OPAQUE;
  }

  step() {
    if (--this.remaining >= 0) return true;
    this.stepsExhausted = true;
    this.limit('analysis_budget');
    return false;
  }

  record(source, context, operation) {
    if (context.collect === false) return;
    const key = JSON.stringify([source, operation]);
    if (!this.operations.has(key)) this.operations.set(key, { operation: source, chain: context.chain, ...operation });
  }

  member(value, key, context) {
    if (value?.choice) return choice(value.choice.map((item) => this.member(item, key, context)));
    if (value?.module) return this.declaration(this.bindings.exported(value.module, key), context);
    if (value?.fields?.has(key)) {
      const result = value.fields.get(key);
      if (value.origin?.length && (result?.fn || result?.fields)) {
        return { ...result, origin: [...value.origin, ...(result.origin ?? [])] };
      }
      return result;
    }

    if (Array.isArray(value)) {
      if (this.invalidObjects.has(value)) return key === 'length' ? DATA : OPAQUE;
      // A superset holds fragments from exclusive branches. Length and index are not that union.
      if (this.supersets.has(value) && (key === 'length' || typeof key === 'number')) return DATA;
      return value[key];
    }
    if (value === undefined || value === null) return undefined;
    if (value?.fields) return this.invalidObjects.has(value.fields) ? OPAQUE : value.open ? DATA : undefined;
    return value === OPAQUE ? OPAQUE : DATA;
  }

  imported(declaration) {
    const clause = ts.isImportSpecifier(declaration) ? declaration.parent.parent
      : ts.isImportClause(declaration) ? declaration : declaration.parent;
    const specifier = clause.parent.moduleSpecifier.text;
    const module = this.bindings.target(declaration.getSourceFile(), specifier);
    return { specifier, module };
  }

  declaration(declaration, context) {
    if (!declaration) return OPAQUE;
    if (declaration.table) return declaration;
    if (ts.isImportSpecifier(declaration) || ts.isNamespaceImport(declaration) || ts.isImportClause(declaration)) {
      const clause = ts.isImportSpecifier(declaration) ? declaration.parent.parent
        : ts.isImportClause(declaration) ? declaration : declaration.parent;
      if (declaration.isTypeOnly || clause.isTypeOnly) return OPAQUE;
      const { specifier, module } = this.imported(declaration);
      const name = ts.isImportClause(declaration) ? 'default' : (declaration.propertyName ?? declaration.name).text;
      if (!module) {
        if (specifier === 'drizzle-orm' && (name === 'sql' || name === 'alias')) return { intrinsic: name };
        if (specifier === 'fastify' && ['default', 'fastify'].includes(name)) return { intrinsic: 'fastify' };
        if (specifier === 'drizzle-orm/node-postgres' && name === 'drizzle') return { intrinsic: 'drizzle' };
        if (specifier === 'drizzle-orm/pg-core' && name === 'pgSchema') return { intrinsic: 'pgSchema' };
        return DATA;
      }
      return ts.isNamespaceImport(declaration) ? { module }
        : this.declaration(this.bindings.exported(module, name), { ...context, env: new Map() });
    }
    if (ts.isFunctionDeclaration(declaration) && declaration.body) {
      return { fn: declaration, env: context.env };
    }
    if (ts.isVariableDeclaration(declaration) && declaration.initializer
      && declaration.parent.flags & ts.NodeFlags.Const) {
      return this.value(declaration.initializer, context);
    }
    if (ts.isBindingElement(declaration) && (ts.isParameter(declaration.parent.parent)
      || ts.isVariableDeclaration(declaration.parent.parent))) {
      return this.bindingValue(declaration, this.declaration(declaration.parent.parent, context), context);
    }
    if (ts.isParameter(declaration)) return OPAQUE;
    return DATA;
  }

  serverOptions(root, context) {
    const entry = this.bindings.files.get(ENTRY);
    const calls = [];
    for (const statement of entry?.statements ?? []) {
      if (!ts.isVariableStatement(statement)) continue;
      for (const { initializer } of statement.declarationList.declarations) {
        if (!initializer) continue;
        const node = unwrapped(ts.isAwaitExpression(initializer) ? initializer.expression : initializer);
        if (ts.isCallExpression(node) && ts.isIdentifier(node.expression)
          && this.value(node.expression, context)?.fn === root) calls.push(node);
      }
    }
    return calls.length === 1 ? this.value(calls[0].arguments[0], context) : OPAQUE;
  }

  bindingValue(element, value, context) {
    if (element.dotDotDotToken) return DATA;
    const pattern = element.parent;
    const key = ts.isArrayBindingPattern(pattern) ? pattern.elements.indexOf(element)
      : nameOf(element.propertyName ?? element.name);
    const member = this.member(value, key, context);
    return member === undefined && element.initializer ? this.value(element.initializer, context) : member;
  }

  bind(pattern, value, context) {
    if (ts.isIdentifier(pattern)) {
      context.env.set(this.bindings.symbol(pattern), value);
    } else {
      for (const element of pattern.elements) {
        if (ts.isBindingElement(element)) this.bind(element.name, this.bindingValue(element, value, context), context);
      }
    }
  }

  identifier(node, context) {
    const symbol = this.bindings.symbol(node);
    if (symbol && this.invalidBindings.has(symbol)) return OPAQUE;
    if (context.env.has(symbol)) return context.env.get(symbol);
    if (node.text === 'undefined' && !symbol?.declarations?.length) return undefined;
    if (!symbol) return DATA;
    // Consts seeded for mount setup keep the value from their declaration.
    // Later registers must not pay to re-walk the same initializer. The first
    // read stores the value, including a read after the seed stopped early.
    if (this.setupCached.has(symbol) && this.setupCache.has(symbol)) return this.setupCache.get(symbol);
    if (this.active.has(symbol)) return OPAQUE;
    this.active.add(symbol);
    try {
      const declaration = symbol.valueDeclaration ?? symbol.declarations?.[0];
      if (context.collect === false && this.bindings.writes.get(symbol)?.some(({ node: write, owner }) =>
        write.getSourceFile() === node.getSourceFile()
        && write.pos < (context.setupPoint?.getSourceFile() === node.getSourceFile() ? context.setupPoint.pos : node.pos)
        && (!owner || owner.pos <= node.pos && node.end <= owner.end))) return OPAQUE;
      if (declaration && ts.isVariableDeclaration(declaration) && declaration.getSourceFile() === node.getSourceFile()
        && declaration.pos > node.pos) return OPAQUE;
      const result = this.declaration(declaration, { ...context, collect: false });
      if (this.setupCached.has(symbol)) this.setupCache.set(symbol, result);
      return result;
    } finally {
      this.active.delete(symbol);
    }
  }

  value(expression, context) {
    const node = unwrapped(expression);
    if (!node || !this.step()) return OPAQUE;
    if (ts.isAwaitExpression(node)) return this.consume(this.value(node.expression, context), context);
    if (ts.isIdentifier(node)) return this.identifier(node, context);
    if (ts.isStringLiteralLike(node)) return node.text;
    if (ts.isNumericLiteral(node)) return Number(node.text);
    if (node.kind === ts.SyntaxKind.TrueKeyword) return true;
    if (node.kind === ts.SyntaxKind.FalseKeyword) return false;
    if (node.kind === ts.SyntaxKind.NullKeyword) return null;
    if (ts.isArrowFunction(node) || ts.isFunctionExpression(node)) return { fn: node, env: context.env };
    if (ts.isArrayLiteralExpression(node)) return this.arrayLiteral(node, context);
    if (ts.isObjectLiteralExpression(node)) return this.object(node, context);
    if (ts.isPropertyAccessExpression(node) || ts.isElementAccessExpression(node)) {
      const key = ts.isPropertyAccessExpression(node) ? node.name.text : this.value(node.argumentExpression, context);
      return typeof key === 'string' || typeof key === 'number'
        ? this.member(this.value(node.expression, context), key, context) : OPAQUE;
    }
    if (ts.isCallExpression(node)) return this.call(node, context);
    if (ts.isTaggedTemplateExpression(node)) return this.sql(node, context);
    if (ts.isConditionalExpression(node)) {
      // A malformed-body sentinel can short-circuit parsing before the Zod
      // result exists. Keep the null and parse outcomes for the success guard.
      const otherwise = unwrapped(node.whenFalse);
      const parse = ts.isCallExpression(otherwise) ? unwrapped(otherwise.expression) : undefined;
      const condition = unwrapped(node.condition);
      const commandGuard = ts.isBinaryExpression(condition)
        && condition.operatorToken.kind === ts.SyntaxKind.EqualsEqualsEqualsToken
        && node.whenTrue.kind === ts.SyntaxKind.NullKeyword
        && parse && ts.isPropertyAccessExpression(parse) && parse.name.text === 'safeParse'
        && this.bindings.commandVariants(parse.expression);
      const test = truth(this.value(node.condition, commandGuard ? { ...context, commandGuard: true } : context));
      if (test === OPAQUE) {
        this.unresolvedWrites(node.whenTrue, context);
        this.unresolvedWrites(node.whenFalse, context);
        return this.limit('unresolved_branch');
      }
      if (test === DATA) {
        const left = this.fork(context);
        const right = this.fork(context);
        const result = choice([this.value(node.whenTrue, left), this.value(node.whenFalse, right)]);
        this.merge(context, [left, right]);
        return result;
      }
      return this.value(test ? node.whenTrue : node.whenFalse, context);
    }
    if (ts.isPrefixUnaryExpression(node) && node.operator === ts.SyntaxKind.ExclamationToken) {
      return choice(alternatives(this.value(node.operand, context)).map((value) => {
        const test = truth(value);
        return typeof test === 'boolean' ? !test : test;
      }));
    }
    if (ts.isBinaryExpression(node)) return this.binary(node, context);
    if (ts.isDeleteExpression(node) || ts.isPostfixUnaryExpression(node)
      || ts.isPrefixUnaryExpression(node) && [ts.SyntaxKind.PlusPlusToken, ts.SyntaxKind.MinusMinusToken].includes(node.operator)) {
      this.assign(ts.isDeleteExpression(node) ? node.expression : node.operand, OPAQUE, context);
      return this.limit('unsupported_effect');
    }
    if (ts.isNewExpression(node)) return this.construct(node, context);
    if (ts.isTemplateExpression(node)) {
      const values = node.templateSpans.map((span) => this.value(span.expression, context));
      if (values.some((value) => value === DATA || value === OPAQUE || value != null
        && !['string', 'number', 'boolean', 'bigint'].includes(typeof value))) return OPAQUE;
      return node.templateSpans.reduce((text, span, index) => text + String(values[index]) + span.literal.text,
        node.head.text);
    }
    return DATA;
  }

  object(node, context) {
    const fields = new Map();
    let open = false;
    for (const property of node.properties) {
      if (ts.isSpreadAssignment(property)) {
        const expression = unwrapped(property.expression);
        const sides = this.fixedSpreadSides(expression);
        if (sides && this.spreadFixedConditional(expression, sides, fields, context, node)) continue;
        const value = this.value(property.expression, context);
        const variants = alternatives(value);
        const known = variants.every((item) => item?.fields && !item.open
          || item === null || item === undefined || item === false);
        if (known) {
          const keys = new Set(variants.flatMap((item) => [...(item?.fields?.keys() ?? [])]));
          for (const key of keys) {
            fields.set(key, choice(variants.map((item) =>
              item?.fields?.has(key) ? this.member(item, key, context) : fields.get(key))));
          }
        } else {
          // An opaque spread can overwrite earlier properties.
          for (const key of fields.keys()) fields.set(key, OPAQUE);
          open = true;
        }
      } else {
        const key = nameOf(property.name);
        if (key === undefined) {
          for (const name of fields.keys()) fields.set(name, OPAQUE);
          open = true;
        } else if (ts.isMethodDeclaration(property)) {
          fields.set(key, { fn: property, env: context.env });
        } else if (ts.isShorthandPropertyAssignment(property)) {
          fields.set(key, this.value(property.name, context));
        } else if (ts.isPropertyAssignment(property)) {
          fields.set(key, this.value(property.initializer, context));
        }
      }
    }
    return { fields, open };
  }

  fixedSpreadSides(expression) {
    if (!ts.isConditionalExpression(expression)) return null;
    const sides = [expression.whenTrue, expression.whenFalse].map(unwrapped);
    return sides.every((item) => ts.isObjectLiteralExpression(item)
      && item.properties.every((entry) => nameOf(entry.name) !== undefined)) ? sides : null;
  }

  spreadFixedConditional(expression, sides, fields, context, node) {
    // Evaluate the condition before inventing keys. A proven side contributes
    // its field values; runtime data forks. Only an unresolved condition can
    // fall back, and only for the entry file's buildServer argument.
    const test = truth(this.value(expression.condition, context));
    if (test === true || test === false) {
      const chosen = this.value(test ? expression.whenTrue : expression.whenFalse, context);
      if (chosen?.fields && !chosen.open) {
        for (const [key, field] of chosen.fields) fields.set(key, field);
        return true;
      }
    } else if (test !== OPAQUE) {
      const left = this.fork(context);
      const right = this.fork(context);
      const present = this.value(expression.whenTrue, left);
      const absent = this.value(expression.whenFalse, right);
      this.merge(context, [left, right]);
      if (present?.fields && absent?.fields && !present.open && !absent.open) {
        const keys = new Set([...present.fields.keys(), ...absent.fields.keys()]);
        for (const key of keys) {
          fields.set(key, choice([
            present.fields.has(key) ? present.fields.get(key) : undefined,
            absent.fields.has(key) ? absent.fields.get(key) : undefined,
          ]));
        }
        return true;
      }
    } else if (this.isBootConfig(node, context)) {
      this.spreadBootConfig(sides, fields, context);
      return true;
    } else {
      this.unresolvedWrites(expression.whenTrue, context);
      this.unresolvedWrites(expression.whenFalse, context);
    }
    for (const item of sides) {
      for (const entry of item.properties) fields.set(nameOf(entry.name), OPAQUE);
    }
    if (test === OPAQUE) this.limits.add('unresolved_branch');
    return true;
  }

  isBootConfig(node, context) {
    const parent = node.parent;
    if (node.getSourceFile().fileName !== ENTRY || !ts.isCallExpression(parent) || parent.arguments[0] !== node) {
      return false;
    }
    const root = this.bindings.exported(SERVER, 'buildServer');
    return Boolean(root && this.value(unwrapped(parent.expression), context)?.fn === root);
  }

  spreadBootConfig(sides, fields, context) {
    // loadMenuDeclarationSetup lives outside the traced module set and reads
    // MENU_DECLARATIONS_FILE. On the buildServer argument the four conditions
    // menuDeclarations and menuDeclarations?.scopeCatalog / scopeResolver /
    // timeDomainAssertions stay unresolved. Each key is that deployment
    // configuration or absent, not a proven value. sourceAssembly.sourceReadPort
    // is traced and takes the general fork above, not this fallback. Not a
    // pattern for any other call-initialized spread.
    const present = new Map();
    for (const side of sides) {
      const value = this.value(side, context);
      const entries = value?.fields && !value.open
        ? [...value.fields]
        : side.properties.flatMap((entry) => {
          const key = nameOf(entry.name);
          return key === undefined ? [] : [[key, DATA]];
        });
      for (const [key, field] of entries) {
        if (!present.has(key)) present.set(key, []);
        present.get(key).push(field === OPAQUE ? DATA : field);
      }
    }
    for (const [key, values] of present) {
      const field = choice(values);
      fields.set(key, values.length < sides.length ? choice([field, undefined]) : field);
    }
  }

  fork(context) {
    return { ...context, env: new Map(context.env), speculative: true };
  }

  arrayAlternatives(value) {
    if (Array.isArray(value)) return [value];
    if (value?.choice && value.choice.every((item) => Array.isArray(item))) return [...value.choice];
    return null;
  }

  arrayLiteral(node, context) {
    // Each alternative is one concrete array. A spread of an unresolved value
    // makes the whole literal unresolved; a spread of runtime data makes that
    // alternative runtime data rather than a guessed list of elements.
    let arrays = [[]];
    for (const element of node.elements) {
      if (ts.isSpreadElement(element)) {
        const spread = this.value(element.expression, context);
        if (alternatives(spread).some((item) => item === OPAQUE)) return OPAQUE;
        const next = [];
        for (const array of arrays) {
          for (const item of alternatives(spread)) {
            if (array === DATA || isRuntime(item)
              || (Array.isArray(item) && (this.supersets.has(item) || this.invalidObjects.has(item)))) {
              next.push(DATA);
            } else if (Array.isArray(item)) next.push([...array, ...item]);
            else if (item == null) next.push(array);
            else next.push(DATA);
          }
        }
        arrays = next.length ? next : [DATA];
      } else {
        const item = this.value(element, context);
        arrays = arrays.map((array) => array === DATA ? DATA : [...array, item]);
      }
    }
    return choice(arrays);
  }

  construct(node, context) {
    const callee = unwrapped(node.expression);
    const args = [...(node.arguments ?? [])];
    if (ts.isIdentifier(callee) && callee.text === 'Set' && !this.bindings.symbol(callee)) {
      const arg = args.length ? this.value(args[0], context) : undefined;
      for (const extra of args.slice(1)) this.value(extra, context);
      return this.setOf(arg);
    }
    for (const arg of args) this.value(arg, context);
    return DATA;
  }

  setOf(value) {
    if (value === undefined) return [];
    if (value === OPAQUE) return OPAQUE;
    if (value?.choice) return choice(value.choice.map((item) => this.setOf(item)));
    if (Array.isArray(value) && !this.invalidObjects.has(value) && !this.supersets.has(value)) {
      return [...new Set(value)];
    }
    return DATA;
  }

  replaceValue(context, from, to) {
    const seen = new Set();
    const visit = (value) => {
      if (value === from) return to;
      if (!value || typeof value !== 'object' || seen.has(value)) return value;
      seen.add(value);
      if (value.choice) {
        let changed = false;
        const next = value.choice.map((item) => {
          const replaced = visit(item);
          if (replaced !== item) changed = true;
          return replaced;
        });
        return changed ? choice(next) : value;
      }
      if (value.fields) {
        let changed = false;
        const fields = new Map();
        for (const [key, field] of value.fields) {
          const replaced = visit(field);
          if (replaced !== field) changed = true;
          fields.set(key, replaced);
        }
        return changed ? { ...value, fields } : value;
      }
      if (Array.isArray(value)) {
        let changed = false;
        const next = value.map((item) => {
          const replaced = visit(item);
          if (replaced !== item) changed = true;
          return replaced;
        });
        if (!changed) return value;
        if (this.supersets.has(value)) this.supersets.add(next);
        if (this.invalidObjects.has(value)) this.invalidObjects.add(next);
        return next;
      }
      return value;
    };
    for (const [key, value] of context.env) {
      const next = visit(value);
      if (next !== value) context.env.set(key, next);
    }
  }

  pushArray(receiver, args, context) {
    // A speculative push must not land on an array shared with another branch.
    // The copy replaces the binding; a branch that returns keeps its copy out
    // of the later merge. A superset's length is not the exact size.
    if (this.supersets.has(receiver)) {
      const append = (array) => {
        for (const arg of args) if (!array.includes(arg)) array.push(arg);
      };
      if (!context.speculative) {
        append(receiver);
        return DATA;
      }
      const copy = receiver.slice();
      this.supersets.add(copy);
      append(copy);
      this.replaceValue(context, receiver, copy);
      return DATA;
    }
    if (context.speculative) {
      const copy = receiver.slice();
      for (const arg of args) copy.push(arg);
      this.replaceValue(context, receiver, copy);
      return copy.length;
    }
    for (const arg of args) receiver.push(arg);
    return receiver.length;
  }

  merge(context, branches) {
    const keys = new Set(branches.flatMap(({ env }) => [...env.keys()]));
    for (const key of keys) {
      const values = branches.map(({ env }) => env.has(key) ? env.get(key) : context.env.get(key));
      if (values.every((value) => value === values[0])) {
        context.env.set(key, values[0]);
        continue;
      }
      const arrays = values.map((value) => this.arrayAlternatives(value));
      if (arrays.every(Boolean)) {
        const flat = arrays.flat();
        if (flat.length > ARRAY_CHOICE_LIMIT || flat.some((array) => this.supersets.has(array))) {
          const union = [];
          const seen = new Set();
          for (const array of flat) {
            for (const item of array) {
              if (seen.has(item)) continue;
              seen.add(item);
              union.push(item);
            }
          }
          this.supersets.add(union);
          context.env.set(key, union);
        } else context.env.set(key, choice(flat));
        continue;
      }
      context.env.set(key, this.mergeValue(values));
    }
  }

  mergeValue(values, stack = new Set()) {
    if (values.every((value) => value === values[0])) return values[0];
    // One unresolved alternative blocks the binding. A resolved fork must not.
    if (values.some((value) => alternatives(value).some((item) => item === OPAQUE))) return OPAQUE;
    if (values.some((value) => value?.fields && this.invalidObjects.has(value.fields))) return OPAQUE;
    if (values.every((value) => value?.fields && !value.open)) {
      if (values.some((value) => stack.has(value))) return choice(values);
      for (const value of values) stack.add(value);
      try {
        const fields = new Map();
        for (const name of new Set(values.flatMap((value) => [...value.fields.keys()]))) {
          fields.set(name, this.mergeValue(values.map((value) =>
            value.fields.has(name) ? value.fields.get(name) : undefined), stack));
        }
        const origin = values[0].origin;
        const sameOrigin = origin && values.every((value) =>
          JSON.stringify(value.origin ?? null) === JSON.stringify(origin));
        return sameOrigin ? { fields, open: false, origin } : { fields, open: false };
      } finally {
        for (const value of values) stack.delete(value);
      }
    }
    return choice(values);
  }

  invalidate(value, seen = new Set()) {
    for (const item of alternatives(value)) {
      if (!item?.fields || seen.has(item.fields)) continue;
      seen.add(item.fields);
      for (const [key, field] of item.fields) {
        this.invalidate(field, seen);
        item.fields.set(key, OPAQUE);
      }
      this.invalidObjects.add(item.fields);
    }
  }

  unresolvedWrites(node, context) {
    // Inspect targets without executing a skipped expression or callback.
    const mark = (target) => {
      const value = unwrapped(target);
      if (ts.isIdentifier(value)) this.invalidBindings.add(this.bindings.symbol(value));
      else if (ts.isPropertyAccessExpression(value) || ts.isElementAccessExpression(value)) {
        const root = bindingRoot(value);
        if (root) {
          const symbol = this.bindings.symbol(root);
          const object = context.env.get(symbol);
          if (Array.isArray(object)) this.invalidObjects.add(object);
          else if (object?.fields) this.invalidate(object);
          else this.invalidBindings.add(symbol);
        }
      } else ts.forEachChild(value, mark);
    };
    const visit = (part) => {
      const target = writeTarget(part);
      if (target) mark(target);
      // A call skipped with the surrounding statement can still mutate the
      // receiver. The array is no longer the concrete value seen so far.
      const called = ts.isCallExpression(part) ? unwrapped(part.expression) : undefined;
      if (called && ts.isPropertyAccessExpression(called)
        && ['push', 'pop', 'shift', 'unshift', 'splice', 'sort', 'reverse', 'fill', 'copyWithin']
          .includes(called.name.text)) {
        const root = bindingRoot(called.expression);
        const object = root && context.env.get(this.bindings.symbol(root));
        if (Array.isArray(object)) this.invalidObjects.add(object);
      }
      ts.forEachChild(part, visit);
    };
    visit(node);
  }

  assign(target, value, context) {
    const node = unwrapped(target);
    if (ts.isIdentifier(node)) {
      const symbol = this.bindings.symbol(node);
      if (!symbol) return this.limit('unsupported_effect');
      context.env.set(symbol, value);
      if (context.closure?.has(symbol)) this.invalidBindings.add(symbol);
      return value;
    }
    if (ts.isPropertyAccessExpression(node) || ts.isElementAccessExpression(node)) {
      const root = bindingRoot(node);
      const symbol = root && this.bindings.symbol(root);
      const receiver = this.value(node.expression, context);
      const key = ts.isPropertyAccessExpression(node) ? node.name.text : this.value(node.argumentExpression, context);
      if (symbol && !context.env.has(symbol)) this.invalidBindings.add(symbol);
      if (Array.isArray(receiver)) {
        if (!context.speculative && Number.isInteger(key) && key >= 0 && key < receiver.length) {
          receiver[key] = value;
          return value;
        }
        this.invalidObjects.add(receiver);
      }
      if (receiver?.fields && ['string', 'number'].includes(typeof key)) {
        receiver.fields.set(key, context.speculative ? OPAQUE : value);
        return value;
      }
      this.invalidate(receiver);
    } else {
      // A destructuring write can change any identifier in its target.
      const invalidate = (part) => {
        if (ts.isIdentifier(part)) this.assign(part, OPAQUE, context);
        else if (ts.isPropertyAccessExpression(part) || ts.isElementAccessExpression(part)) {
          this.assign(part, OPAQUE, context);
        } else ts.forEachChild(part, invalidate);
      };
      invalidate(node);
    }
    return this.limit('unsupported_effect');
  }

  binary(node, context) {
    const op = node.operatorToken.kind;
    if (op >= ts.SyntaxKind.FirstAssignment && op <= ts.SyntaxKind.LastAssignment) {
      if (op === ts.SyntaxKind.EqualsToken) return this.assign(node.left, this.value(node.right, context), context);
      if (op === ts.SyntaxKind.QuestionQuestionEqualsToken) return this.nullishAssign(node, context);
      this.assign(node.left, OPAQUE, context);
      this.unresolvedWrites(node.right, context);
      return this.limit('unsupported_effect');
    }
    const left = this.value(node.left, context);
    if ([ts.SyntaxKind.AmpersandAmpersandToken, ts.SyntaxKind.BarBarToken, ts.SyntaxKind.QuestionQuestionToken].includes(op)) {
      const nullish = op === ts.SyntaxKind.QuestionQuestionToken;
      const items = alternatives(left);
      const tests = items.map((item) => {
        if (item === OPAQUE || item === DATA) return item;
        return nullish ? item == null : truth(item) === (op === ts.SyntaxKind.AmpersandAmpersandToken);
      });
      // One unresolved alternative must not erase a proven boolean. It also
      // must not open a side that no proven alternative selects.
      const proven = tests.flatMap((test, index) => test === OPAQUE ? [] : [[test, items[index]]]);
      if (!proven.length) {
        // A fully unresolved operand stays unresolved. It is not runtime data,
        // and its fallback's assignments are not facts.
        this.unresolvedWrites(node.right, context);
        return this.limit('unresolved_branch');
      }
      if (proven.length !== tests.length) this.limits.add('unresolved_branch');
      const provenTests = proven.map(([test]) => test);
      const provenItems = proven.map(([, item]) => item);
      if (provenTests.every((test) => test === true)) return this.value(node.right, context);
      if (provenTests.every((test) => test === false)) return choice(provenItems);
      // && / || with a runtime-unknown operand can still select the other side.
      // ?? does too when that operand is not proven non-nullish: an unknown
      // value can be null, the same way if (DATA) takes both branches.
      const right = this.fork(context);
      const result = this.value(node.right, right);
      this.merge(context, [context, right]);
      // Keep only the alternatives for which the left operand is selected.
      const retained = provenItems.flatMap((item, index) => {
        if (provenTests[index] === true) return [];
        if (item !== DATA || nullish) return [item];
        return [op === ts.SyntaxKind.AmpersandAmpersandToken ? FALSY_DATA : TRUTHY_DATA];
      });
      return choice([...retained, result]);
    }
    const right = this.value(node.right, context);
    if (op === ts.SyntaxKind.EqualsEqualsEqualsToken || op === ts.SyntaxKind.ExclamationEqualsEqualsToken) {
      return choice(alternatives(left).flatMap((a) => alternatives(right).map((b) => {
        if (a === OPAQUE || b === OPAQUE) return OPAQUE;
        if (isRuntime(a) || isRuntime(b)) return DATA;
        return (a === b) === (op === ts.SyntaxKind.EqualsEqualsEqualsToken);
      })));
    }
    return [...alternatives(left), ...alternatives(right)].includes(OPAQUE) ? OPAQUE : DATA;
  }

  nullishAssign(node, context) {
    const current = this.value(node.left, context);
    const items = alternatives(current);
    const tests = items.map((item) => item === OPAQUE || item === DATA ? item : item == null);
    const proven = tests.flatMap((test, index) => test === OPAQUE ? [] : [[test, items[index]]]);
    if (!proven.length) {
      this.unresolvedWrites(node.right, context);
      this.assign(node.left, OPAQUE, context);
      return this.limit('unresolved_branch');
    }
    if (proven.length !== tests.length) this.limits.add('unresolved_branch');
    const provenTests = proven.map(([test]) => test);
    const provenItems = proven.map(([, item]) => item);
    if (provenTests.every((test) => test === false)) return choice(provenItems);
    if (provenTests.every((test) => test === true)) {
      const assigned = this.value(node.right, context);
      this.assign(node.left, assigned, context);
      return assigned;
    }
    const rightContext = this.fork(context);
    const assigned = this.value(node.right, rightContext);
    this.merge(context, [context, rightContext]);
    const retained = provenItems.flatMap((item, index) => provenTests[index] === true ? [] : [item]);
    const result = choice([...retained, assigned]);
    this.assign(node.left, result, context);
    return result;
  }

  consume(value, context) {
    return choice(alternatives(value).map((item) => {
      if (!item?.query || item.prepared) return item;
      if (!item.ready) return this.limit('unresolved_call');
      for (const { source, chain, operation } of item.query) {
        this.record(source, { ...context, chain }, operation);
      }
      return DATA;
    }));
  }

  queryCall(receiver, method, args, node, context) {
    const table = args[0]?.table;
    const locationOfTable = () => ({
      source: location(node, node.expression.name.getStart()),
      chain: context.chain,
      operation: { table },
    });
    if (receiver === DB) {
      if (SELECT.has(method)) return { query: [], kind: 'select', ready: false };
      if (WRITES.has(method) && table) {
        return { query: [locationOfTable()], kind: method, ready: method === 'delete' };
      }
      if (method === 'execute') {
        return choice(alternatives(args[0]).map((arg) => arg?.sql
          ? { query: [{ source: arg.source, chain: context.chain, operation: { sql: arg.sql } }], ready: true }
          : this.limit('unresolved_call')));
      }
      if (method === 'transaction' && args[0]?.fn) {
        return this.consume(this.invoke(args[0], [DB], context), context);
      }
      return this.limit('unresolved_call');
    }
    if (method === 'from' && receiver.kind === 'select' && !receiver.ready && table) {
      return { ...receiver, query: [locationOfTable()], ready: true };
    }
    if (receiver.ready && receiver.kind === 'select' && JOINS.has(method) && (table || args[0]?.sql)) {
      return table ? { ...receiver, query: [...receiver.query, locationOfTable()] } : receiver;
    }
    if (method === 'values' && receiver.kind === 'insert' || method === 'set' && receiver.kind === 'update') {
      return { ...receiver, ready: true };
    }
    if (receiver.ready && method === 'execute') return this.consume({ ...receiver, prepared: false }, context);
    if (receiver.ready && !receiver.prepared) {
      if (method === 'prepare') return { ...receiver, prepared: true };
      if (QUERY_MODIFIERS.has(method)) return receiver;
      if (['then', 'catch', 'finally'].includes(method)) return this.consume(receiver, context);
    }
    return this.limit('unresolved_call');
  }

  call(node, context, known) {
    const callee = unwrapped(node.expression);
    const property = ts.isPropertyAccessExpression(callee) || ts.isElementAccessExpression(callee);
    // `known` boxes a receiver that may itself be undefined. A default
    // parameter would treat that undefined as "not passed" and evaluate the
    // same choice again.
    const receiver = property
      ? (known ? known.receiver : this.value(callee.expression, context))
      : undefined;
    // One call on a choice is one call on each alternative. Narrow the binding
    // in the fork first so a later push merges the copies, not the stale ones.
    if (property && !known && receiver?.choice) {
      const forks = receiver.choice.map((item) => {
        const fork = this.fork(context);
        this.replaceValue(fork, receiver, item);
        return { fork, result: this.call(node, fork, { receiver: item }) };
      });
      this.merge(context, forks.map(({ fork }) => fork));
      return choice(forks.map(({ result }) => result));
    }
    const key = property
      ? (ts.isPropertyAccessExpression(callee) ? callee.name.text : this.value(callee.argumentExpression, context))
      : undefined;
    const value = known && Object.hasOwn(known, 'value') ? known.value
      : property ? (typeof key === 'string' || typeof key === 'number' ? this.member(receiver, key, context) : OPAQUE)
      : this.value(callee, context);
    if (node.questionDotToken || callee.questionDotToken) {
      const checked = node.questionDotToken ? value : receiver;
      if (checked == null) return undefined;
      if (checked === OPAQUE) {
        // `?.` says the author considered a missing receiver. It is not proof
        // that an unresolved receiver is nullish, so ?? must not take a fallback.
        return this.limit('unresolved_call');
      }
      if (checked?.choice && !(known && Object.hasOwn(known, 'value'))) {
        const results = [];
        const forks = [];
        for (const item of checked.choice) {
          if (item == null) {
            results.push(undefined);
            continue;
          }
          if (item === OPAQUE) {
            results.push(this.limit('unresolved_call'));
            continue;
          }
          const fork = this.fork(context);
          if (node.questionDotToken) results.push(this.call(node, fork, { receiver, value: item }));
          else {
            this.replaceValue(fork, receiver, item);
            results.push(this.call(node, fork, { receiver: item }));
          }
          forks.push(fork);
        }
        if (forks.length) this.merge(context, [context, ...forks]);
        return choice(results);
      }
    }
    const args = node.arguments.map((arg) => this.value(arg, context));
    // A fresh Symbol is truthy and can be compared with runtime input. Its
    // identity is not stable across repeated abstract evaluations.
    if (context.commandGuard && ts.isIdentifier(callee) && callee.text === 'Symbol'
      && !this.bindings.symbol(callee)) return TRUTHY_DATA;
    if (value?.intrinsic === 'fastify') return FASTIFY;
    if (value?.intrinsic === 'drizzle') return DB;
    if (value?.intrinsic === 'alias') return args[0]?.table ? args[0] : OPAQUE;
    if (value?.intrinsic === 'pgSchema') return typeof args[0] === 'string' ? { pgSchema: args[0] } : OPAQUE;
    if (value?.fn) return this.invoke(value, args, context);
    if (ts.isPropertyAccessExpression(callee)) {
      const method = callee.name.text;
      if (method === 'safeParse' && args.length === 1 && receiver === DATA) {
        const variants = this.bindings.commandVariants(callee.expression);
        if (variants) {
          const known = variants.filter((op) => typeof op === 'string');
          if (known.length !== variants.length) this.limit('unresolved_branch');
          const failure = { fields: new Map([['success', false], ['error', DATA]]) };
          if (!known.length) return failure;
          const data = choice(known.map((op) => ({
            fields: new Map([['op', op]]), open: true, command: true,
          })));
          return choice([{ fields: new Map([['success', true], ['data', data]]) }, failure]);
        }
      }
      if (Array.isArray(receiver) && this.invalidObjects.has(receiver)) {
        // The elements are unknown, not an analysis failure: a later length
        // check must still reach the non-empty query.
        if (['map', 'flatMap', 'filter'].includes(method)) {
          if (args[0]?.fn) this.unresolvedWrites(args[0].fn.body, { env: args[0].env });
          this.limits.add('dynamic_loop');
          return DATA;
        }
        return this.limit('unresolved_call');
      }
      if (receiver === FASTIFY && method === 'withTypeProvider' && !args.length) return FASTIFY;
      if (receiver === DB || receiver?.query) return this.queryCall(receiver, method, args, node, context);
      if (PROMISE_CONSUMERS.has(method) && ts.isIdentifier(callee.expression) && callee.expression.text === 'Promise'
        && !this.bindings.symbol(callee.expression) && Array.isArray(args[0])) {
        for (const item of args[0]) this.consume(item, context);
        return DATA;
      }
      if (receiver?.pgSchema && method === 'view' && typeof args[0] === 'string') {
        return { table: `${receiver.pgSchema}.${args[0]}` };
      }
      // `.with().as()` configures a view; the relation name stays on the symbol.
      if (receiver?.table && (method === 'with' || method === 'as')) return receiver;
      if (receiver?.intrinsic === 'sql' && method === 'join') return this.sqlJoin(args, node);
      if (Array.isArray(receiver) && method === 'push' && !this.invalidObjects.has(receiver)) {
        return this.pushArray(receiver, args, context);
      }
      if (Array.isArray(receiver) && method === 'includes' && args[0] !== DATA && args[0] !== OPAQUE) {
        // A superset may contain the element because another branch pushed it.
        if (this.supersets.has(receiver)) return receiver.includes(args[0]) ? DATA : false;
        return receiver.includes(args[0]);
      }
      if (Array.isArray(receiver) && this.supersets.has(receiver) && ARRAY_CALLBACKS.has(method)) {
        if (args[0]?.fn) this.unresolvedWrites(args[0].fn.body, { env: args[0].env });
        this.limits.add('dynamic_loop');
        return DATA;
      }
      if (Array.isArray(receiver) && method === 'find' && args[0]?.fn) {
        if (receiver.length > 32) return this.limit('analysis_budget');
        const options = [];
        for (const entry of receiver) {
          const match = truth(this.invoke(args[0], [entry], context));
          if (match === OPAQUE) return this.limit('unresolved_branch');
          if (match === true) return choice([...options, entry]);
          if (match === DATA) options.push(entry);
        }
        return choice([...options, undefined]);
      }
      if (Array.isArray(receiver) && ARRAY_CALLBACKS.has(method)
        && args[0]?.fn) {
        if (receiver.length > 32) return this.limit('analysis_budget');
        const results = [];
        // some/every can short-circuit before reaching later elements.
        for (const [index, item] of receiver.entries()) {
          const result = this.invoke(args[0], [item, index, receiver], context);
          if (method === 'some' || method === 'every') {
            const test = truth(result);
            if (test === OPAQUE) return this.limit('unresolved_branch');
            if (test === (method === 'some')) return test;
          }
          results.push(result);
        }
        if (method === 'map') return results;
        if (method === 'forEach') return undefined;
        if (method === 'filter') {
          const kept = [];
          for (const [index, item] of receiver.entries()) {
            const test = truth(results[index]);
            if (test !== true && test !== false) return DATA;
            if (test) kept.push(item);
          }
          return kept;
        }
        if (method === 'flatMap') {
          const flat = [];
          for (const result of results) {
            if (Array.isArray(result) && !this.invalidObjects.has(result)) flat.push(...result);
            else if (result?.choice || result === DATA || result === OPAQUE) return DATA;
            else flat.push(result);
          }
          return flat;
        }
        return DATA;
      }
      if (value === DATA && ARRAY_CALLBACKS.has(method) && args[0]?.fn) {
        this.unresolvedWrites(args[0].fn.body, { env: args[0].env });
        this.limit('dynamic_loop');
        return DATA;
      }
    }
    if (context.collect !== false) {
      this.invalidate(receiver);
      for (const arg of args) {
        this.invalidate(arg);
        if (arg?.fn?.body) this.unresolvedWrites(arg.fn.body, { env: arg.env });
      }
    }
    if (value === OPAQUE || value === undefined || value?.choice
      || ts.isIdentifier(callee) && !this.bindings.symbol(callee) || args.some((arg) => arg?.fn || arg?.query)
      || ts.isElementAccessExpression(callee)) {
      return this.limit('unresolved_call');
    }
    this.limits.add('unresolved_call');
    return DATA;
  }

  sqlText(value) {
    if (value?.choice) return value.choice.map((item) => this.sqlText(item)).join(' ');
    if (typeof value?.sql === 'string') return value.sql;
    if (typeof value?.table === 'string') return value.table;
    return '__dynamic_value__';
  }

  sqlJoin(args, node) {
    const separator = typeof args[1]?.sql === 'string' ? args[1].sql : '';
    // A predicate can be null on one reachable branch and an array on another.
    // Join every concrete array; a null alternative runs no statement.
    const lists = alternatives(args[0]).filter((item) => Array.isArray(item) && !this.invalidObjects.has(item));
    const sql = lists.length
      ? lists.map((parts) => parts.map((part) => this.sqlText(part)).join(separator)).join(separator)
      : '__dynamic_value__';
    return { sql, source: location(node) };
  }

  sql(node, context) {
    const tag = this.value(node.tag, context);
    if (tag?.intrinsic !== 'sql') return OPAQUE;
    const template = node.template;
    let sql = ts.isTemplateExpression(template) ? template.head.text : template.text;
    for (const span of template.templateSpans ?? []) {
      sql += this.sqlText(this.value(span.expression, context)) + span.literal.text;
    }
    return { sql, source: location(node) };
  }

  invoke(callable, args, caller, entry = false) {
    const { fn, env, origin = [] } = callable;
    if (this.active.has(fn)) return this.limit('recursive_call');
    if (this.active.size > 48) return this.limit('analysis_budget');
    this.active.add(fn);
    try {
      const step = location(fn);
      const chain = entry ? caller.chain : [...caller.chain, ...origin, step];
      const context = { env: new Map(env), closure: env, chain, collect: caller.collect, speculative: caller.speculative };
      fn.parameters.forEach((param, index) => {
        const passed = args[index];
        const value = passed === undefined && param.initializer ? this.value(param.initializer, context)
          : passed;
        this.bind(param.name, value, context);
      });
      if (!fn.body) return OPAQUE;
      const flow = ts.isBlock(fn.body) ? this.block(fn.body.statements, context)
        : { returns: [this.value(fn.body, context)] };
      const returned = choice([...flow.returns, ...(flow.next ? [undefined] : [])]);
      const result = entry || (ts.getCombinedModifierFlags(fn) & ts.ModifierFlags.Async)
        ? this.consume(returned, context) : returned;
      return this.withOrigin(result, step);
    } finally {
      this.active.delete(fn);
    }
  }

  withOrigin(value, step) {
    if (value?.choice) return choice(value.choice.map((item) => this.withOrigin(item, step)));
    if (value?.fn || (value?.fields && [...value.fields.values()].some((item) => item?.fn))) {
      return { ...value, origin: [step, ...(value.origin ?? [])] };
    }
    return value;
  }

  block(statements, context) {
    const returns = [];
    for (const statement of statements) {
      if (!this.step()) return { returns, next: false };
      const flow = this.statement(statement, context);
      returns.push(...flow.returns);
      if (!flow.next) return { returns, next: false };
    }
    return { returns, next: true };
  }

  statement(node, context) {
    if (ts.isBlock(node)) return this.block(node.statements, context);
    if (ts.isReturnStatement(node)) {
      return { returns: [node.expression ? this.value(node.expression, context) : undefined], next: false };
    }
    if (ts.isThrowStatement(node)) {
      this.value(node.expression, context);
      return { returns: [], next: false };
    }
    if (ts.isVariableStatement(node)) {
      for (const declaration of node.declarationList.declarations) {
        const value = declaration.initializer ? this.value(declaration.initializer, context) : DATA;
        this.bind(declaration.name, value, context);
      }
    } else if (ts.isExpressionStatement(node)) {
      this.value(node.expression, context);
    } else if (ts.isIfStatement(node)) {
      return this.branch(node, context);
    } else if (ts.isSwitchStatement(node)) {
      return this.switchFlow(node, context);
    } else if (ts.isTryStatement(node)) {
      const body = this.statement(node.tryBlock, context);
      if (node.catchClause) this.limit('exception_handler');
      const finalizer = node.finallyBlock && this.statement(node.finallyBlock, context);
      return finalizer && !finalizer.next ? finalizer : body;
    } else if (ts.isForOfStatement(node) && ts.isVariableDeclarationList(node.initializer)) {
      const list = this.value(node.expression, context);
      if (Array.isArray(list) && !this.invalidObjects.has(list) && !this.supersets.has(list) && list.length <= 32) {
        const returns = [];
        for (const item of list) {
          const child = { ...context, env: new Map(context.env) };
          this.bind(node.initializer.declarations[0].name, item, child);
          const flow = this.statement(node.statement, child);
          returns.push(...flow.returns);
          if (!flow.next) return { returns, next: false };
          this.merge(context, [child]);
        }
        return { returns, next: true };
      }
      this.unresolvedWrites(node.statement, context);
      this.limit('dynamic_loop');
    } else if (!ts.isFunctionDeclaration(node) && !ts.isTypeAliasDeclaration(node)
      && !ts.isInterfaceDeclaration(node) && !ts.isEmptyStatement(node)) {
      this.limit('unsupported_statement');
      return { returns: [], next: false };
    }
    return { returns: [], next: true };
  }

  switchFlow(node, context) {
    const clauses = [...node.caseBlock.clauses];
    const labels = clauses.map((clause) => {
      if (ts.isDefaultClause(clause)) return null;
      const expr = unwrapped(clause.expression);
      return ts.isStringLiteralLike(expr) || ts.isNumericLiteral(expr) ? this.value(expr, context) : OPAQUE;
    });
    const unknown = () => {
      this.limit('unresolved_branch');
      return { returns: [], next: false };
    };
    if (labels.includes(OPAQUE)) return unknown();
    const runCase = (value, child) => {
      if (isRuntime(value) || value === OPAQUE || value?.choice) return unknown();
      let start = clauses.findIndex((clause, index) => ts.isCaseClause(clause) && labels[index] === value);
      if (start < 0) start = clauses.findIndex(ts.isDefaultClause);
      const statements = start < 0 ? [] : clauses.slice(start).flatMap((clause) => [...clause.statements]);
      const exit = statements.findIndex((stmt) => ts.isBreakStatement(stmt) && !stmt.label);
      return this.block(exit < 0 ? statements : statements.slice(0, exit), child);
    };
    const selector = unwrapped(node.expression);
    if (ts.isPropertyAccessExpression(selector) && selector.name.text === 'op' && ts.isIdentifier(selector.expression)) {
      const receiver = this.value(selector.expression, context);
      if (receiver?.choice && receiver.choice.some((item) => item?.command)) {
        // Each additional accepted command can enter a separate service
        // workflow. Award the extra allowance once for this route.
        if (!this.commandBudget) {
          this.remaining += 2000 * (receiver.choice.length - 1);
          this.commandBudget = true;
        }
        const returns = [];
        const continuing = [];
        for (const variant of receiver.choice) {
          const child = this.fork(context);
          this.replaceValue(child, receiver, variant);
          const flow = runCase(this.member(variant, selector.name.text, child), child);
          returns.push(...flow.returns);
          if (flow.next) continuing.push(child);
        }
        if (continuing.length) this.merge(context, continuing);
        return { returns, next: continuing.length > 0 };
      }
      return runCase(this.member(receiver, selector.name.text, context), context);
    }
    return runCase(this.value(node.expression, context), context);
  }

  branch(node, context) {
    const test = this.value(node.expression, context);
    const outcomes = new Set(alternatives(test).map(truth));
    if (outcomes.has(OPAQUE)) {
      this.limit('unresolved_branch');
      outcomes.delete(OPAQUE);
    }
    const returns = [];
    const continuing = [];
    const branches = [];
    for (const [take, branch] of [[true, node.thenStatement], [false, node.elseStatement]]) {
      if (!outcomes.has(take) && !outcomes.has(DATA)) continue;
      const child = this.fork(context);
      child.speculative = context.speculative || outcomes.size > 1 || outcomes.has(DATA);
      const flow = branch ? this.statement(branch, child) : { returns: [], next: true };
      if (flow.next) {
        continuing.push(take);
        branches.push(child);
      }
      returns.push(...flow.returns);
    }
    if (branches.length) this.merge(context, branches);
    if (continuing.length === 1) this.refine(node.expression, context, continuing[0]);
    return { returns, next: continuing.length > 0 };
  }

  refine(expression, context, take) {
    let node = unwrapped(expression);
    if (ts.isPrefixUnaryExpression(node) && node.operator === ts.SyntaxKind.ExclamationToken) {
      node = unwrapped(node.operand);
      take = !take;
    }
    if (!ts.isPropertyAccessExpression(node) || !ts.isIdentifier(node.expression)) return;
    const symbol = this.bindings.symbol(node.expression);
    const value = context.env.get(symbol);
    if (!value?.choice) return;
    const candidates = value.choice.filter((item) => {
      const test = truth(this.member(item, node.name.text, context));
      return test === take || test === DATA;
    });
    if (candidates.length) context.env.set(symbol, choice(candidates));
  }

  registrationContexts(node, initial) {
    const loops = [];
    for (let parent = node.parent; parent && !ts.isFunctionLike(parent); parent = parent.parent) {
      if (ts.isForOfStatement(parent)) loops.unshift(parent);
      else if (ts.isIterationStatement(parent, false) || ts.isIfStatement(parent) || ts.isSwitchStatement(parent)) {
        return [];
      }
    }
    let contexts = [initial];
    for (const loop of loops) {
      if (!ts.isVariableDeclarationList(loop.initializer)
        || !(loop.initializer.flags & ts.NodeFlags.Const)) return [];
      contexts = contexts.flatMap((context) => {
        const list = this.value(loop.expression, context);
        if (!Array.isArray(list) || this.supersets.has(list) || list.length > 32) return [];
        return list.map((item) => {
          const child = { env: new Map(context.env), chain: [] };
          this.bind(loop.initializer.declarations[0].name, item, child);
          return child;
        });
      });
      if (contexts.length > 64) return [];
    }
    return contexts;
  }

  controlGated(node) {
    for (let parent = node.parent; parent && !ts.isFunctionLike(parent); parent = parent.parent) {
      if (ts.isIterationStatement(parent, false) || ts.isIfStatement(parent)
        || ts.isSwitchStatement(parent) || ts.isTryStatement(parent)) return true;
    }
    return false;
  }

  bindingNames(name, names) {
    if (ts.isIdentifier(name)) names.push(name);
    else if (ts.isObjectBindingPattern(name) || ts.isArrayBindingPattern(name)) {
      for (const element of name.elements) {
        if (ts.isBindingElement(element)) this.bindingNames(element.name, names);
      }
    }
  }

  isBindingName(node) {
    const parent = node.parent;
    if (!parent || parent.name !== node) return false;
    return ts.isVariableDeclaration(parent) || ts.isParameter(parent) || ts.isBindingElement(parent)
      || ts.isFunctionDeclaration(parent) || ts.isFunctionExpression(parent)
      || ts.isClassDeclaration(parent) || ts.isClassExpression(parent)
      || ts.isCatchClause(parent) || ts.isTypeParameterDeclaration(parent);
  }

  isPropertyName(node) {
    const parent = node.parent;
    if (!parent || parent.name !== node) return false;
    return ts.isPropertyAccessExpression(parent) || ts.isPropertyAssignment(parent)
      || ts.isMethodDeclaration(parent) || ts.isGetAccessor(parent) || ts.isSetAccessor(parent)
      || ts.isPropertyDeclaration(parent) || ts.isEnumMember(parent);
  }

  readSymbols(node) {
    const reads = new Set();
    const walk = (current) => {
      if (!current || ts.isTypeNode(current)) return;
      if (ts.isIdentifier(current)) {
        if (!this.isBindingName(current) && !this.isPropertyName(current)) {
          const symbol = this.bindings.symbol(current);
          if (symbol) reads.add(symbol);
        }
        return;
      }
      ts.forEachChild(current, walk);
    };
    walk(node);
    return reads;
  }

  symbolWrittenIn(symbol, fn) {
    return this.bindings.writes.get(symbol)?.some(({ node }) => node.getSourceFile() === fn.getSourceFile()
      && fn.pos <= node.pos && node.end <= fn.end) ?? false;
  }

  constInitializers(declaration, fn) {
    if (!declaration || declaration.getSourceFile() !== fn.getSourceFile()) return undefined;
    if (declaration.pos < fn.pos || declaration.end > fn.end) return undefined;
    if (ts.isVariableDeclaration(declaration)) {
      if (!(declaration.parent.flags & ts.NodeFlags.Const) || !declaration.initializer) return undefined;
      return [declaration.initializer];
    }
    if (!ts.isBindingElement(declaration)) return undefined;
    const variable = declaration.parent?.parent;
    if (!variable || !ts.isVariableDeclaration(variable) || !(variable.parent.flags & ts.NodeFlags.Const)) {
      return undefined;
    }
    if (variable.pos < fn.pos || variable.end > fn.end) return undefined;
    const initializers = [];
    if (variable.initializer) initializers.push(variable.initializer);
    if (declaration.initializer) initializers.push(declaration.initializer);
    return initializers.length ? initializers : undefined;
  }

  // A cached const is the value at its declaration. A later property write to
  // an object it holds would stay invisible, so such a const is not cached.
  setupDependsOnWrite(symbol, fn, seen) {
    if (!symbol || seen.has(symbol)) return false;
    seen.add(symbol);
    if (this.symbolWrittenIn(symbol, fn)) return true;
    const initializers = this.constInitializers(symbol.valueDeclaration ?? symbol.declarations?.[0], fn);
    if (!initializers) return false;
    for (const initializer of initializers) {
      for (const read of this.readSymbols(initializer)) {
        if (this.setupDependsOnWrite(read, fn, seen)) return true;
      }
    }
    return false;
  }

  declarationOf(node) {
    const symbol = this.bindings.symbol(node);
    return symbol?.valueDeclaration ?? symbol?.declarations?.[0];
  }

  importedFunction(declaration) {
    if (!(ts.isImportSpecifier(declaration) || ts.isImportClause(declaration))) return undefined;
    const clause = ts.isImportSpecifier(declaration) ? declaration.parent.parent : declaration;
    if (declaration.isTypeOnly || clause.isTypeOnly) return undefined;
    const { module } = this.imported(declaration);
    if (!module) return undefined;
    const name = ts.isImportClause(declaration) ? 'default' : (declaration.propertyName ?? declaration.name).text;
    return this.bindings.exported(module, name);
  }

  functionFromIdentifier(node) {
    let declaration = this.declarationOf(node);
    const seen = new Set();
    while (declaration && !seen.has(declaration) && seen.size < 8) {
      seen.add(declaration);
      if (ts.isFunctionDeclaration(declaration) || ts.isFunctionExpression(declaration)
        || ts.isArrowFunction(declaration)) return declaration;
      if (ts.isVariableDeclaration(declaration)) {
        const init = declaration.initializer && unwrapped(declaration.initializer);
        if (init && (ts.isFunctionExpression(init) || ts.isArrowFunction(init))) return init;
        if (init && ts.isIdentifier(init)) {
          declaration = this.declarationOf(init);
          continue;
        }
        return undefined;
      }
      if (ts.isExportSpecifier(declaration)) {
        const local = this.bindings.checker.getExportSpecifierLocalTargetSymbol(declaration);
        declaration = local?.valueDeclaration ?? local?.declarations?.[0];
        continue;
      }
      const imported = this.importedFunction(declaration);
      if (imported) {
        declaration = imported;
        continue;
      }
      return undefined;
    }
    return undefined;
  }

  syntacticPlugins(expression, seen = new Set()) {
    const node = unwrapped(expression);
    if (!node || seen.has(node)) return [];
    seen.add(node);
    if (ts.isFunctionExpression(node) || ts.isArrowFunction(node)) return [node];
    if (ts.isIdentifier(node)) {
      const fn = this.functionFromIdentifier(node);
      return fn ? [fn] : [];
    }
    if (ts.isConditionalExpression(node)) {
      return [...this.syntacticPlugins(node.whenTrue, seen), ...this.syntacticPlugins(node.whenFalse, seen)];
    }
    if (ts.isBinaryExpression(node) && [ts.SyntaxKind.BarBarToken, ts.SyntaxKind.AmpersandAmpersandToken,
      ts.SyntaxKind.QuestionQuestionToken].includes(node.operatorToken.kind)) {
      return [...this.syntacticPlugins(node.left, seen), ...this.syntacticPlugins(node.right, seen)];
    }
    return [];
  }

  seedSetup(fn, context) {
    // One evaluation of the function's consts, shared by every register.
    // Option evaluation used to re-walk each initializer, so a later mount
    // paid for every earlier branch and could exhaust its own step budget.
    // A const whose initializer reads a symbol this function writes — directly,
    // or through an object another const holds, including a property write —
    // is not cached. The cache can also fill on the first later read, from a
    // mount or a handler, when the seed stops early. That overrun still flags
    // every mount.
    if (!fn?.body || !ts.isBlock(fn.body)) return;
    const names = [];
    const walk = (node) => {
      if (node !== fn && ts.isFunctionLike(node)) return;
      if (ts.isVariableDeclaration(node) && node.initializer
        && (node.parent.flags & ts.NodeFlags.Const) && !this.controlGated(node)) {
        this.bindingNames(node.name, names);
      }
      ts.forEachChild(node, walk);
    };
    walk(fn.body);
    for (const name of names) {
      const symbol = this.bindings.symbol(name);
      if (symbol && !this.bindings.writes.get(symbol)?.length
        && !this.setupDependsOnWrite(symbol, fn, new Set())) this.setupCached.add(symbol);
    }
    for (const name of names) {
      if (!this.step()) return;
      const symbol = this.bindings.symbol(name);
      if (!symbol || !this.setupCached.has(symbol) || this.setupCache.has(symbol)) continue;
      this.identifier(name, { ...context, collect: false, setupPoint: name });
    }
  }

  mountPlugins() {
    const root = this.bindings.exported(SERVER, 'buildServer');
    const mounts = new Map();
    if (!root || !ts.isFunctionDeclaration(root)) return mounts;

    const noteUnresolved = (fn, seen) => {
      if (!fn || seen.has(fn)) return;
      seen.add(fn);
      if (!mounts.has(fn)) mounts.set(fn, []);
      const list = mounts.get(fn);
      if (!list.some((mount) => mount.prefixUnresolved)) {
        list.push({
          prefix: '',
          context: { env: new Map(), chain: [], collect: false },
          overrun: true,
          prefixUnresolved: true,
        });
      }
      for (const nested of this.bindings.mountCalls.get(fn) ?? []) {
        if (!nested.arguments[0]) continue;
        for (const child of this.syntacticPlugins(nested.arguments[0])) noteUnresolved(child, seen);
      }
    };
    // The step budget ran out before this mount's receiver, plugin or prefix
    // was known. Record the plugin (or, if it cannot be named, the call's
    // file) so its routes stay analysis_budget instead of disappearing.
    const noteBudget = (call, pluginFn, ancestors) => {
      const found = (pluginFn ? [pluginFn] : this.syntacticPlugins(call.arguments[0]))
        .filter((target) => target && !ancestors.has(target));
      if (!found.length) {
        this.overrunFiles.add(call.getSourceFile().fileName);
        return;
      }
      const seen = new Set();
      for (const target of found) noteUnresolved(target, seen);
    };
    const visit = (fn, context, prefix, ancestors, inheritedOverrun) => {
      if (ancestors.has(fn) || ancestors.size >= 16) return;
      const parents = new Set([...ancestors, fn]);
      for (const call of this.bindings.mountCalls.get(fn) ?? []) {
        // A conditional or iterated mount needs control-flow proof. The
        // supported mounts are standalone calls in the component's scope.
        let statement = call.parent;
        if (ts.isAwaitExpression(statement)) statement = statement.parent;
        if (!ts.isExpressionStatement(statement) || statement.parent !== fn.body) continue;
        this.remaining = 16000;
        this.stepsExhausted = false;
        if (this.value(call.expression.expression, context) !== FASTIFY) {
          if (this.stepsExhausted) noteBudget(call, undefined, parents);
          continue;
        }
        const plugin = this.value(call.arguments[0], context);
        if (!plugin?.fn || parents.has(plugin.fn)) {
          if (this.stepsExhausted) noteBudget(call, plugin?.fn, parents);
          continue;
        }
        const setup = { ...context, collect: false, setupPoint: call };
        const options = call.arguments[1] ? this.value(call.arguments[1], setup) : { fields: new Map() };
        const suffix = this.member(options, 'prefix', context);
        if (suffix !== undefined && (typeof suffix !== 'string' || suffix && !suffix.startsWith('/'))) {
          if (this.stepsExhausted) noteBudget(call, plugin.fn, parents);
          continue;
        }
        const mounted = prefix + (suffix ?? '').replace(/\/$/, '');
        const overrun = inheritedOverrun || this.stepsExhausted;
        const child = { env: new Map(plugin.env), chain: [], collect: false };
        if (plugin.fn.parameters[0]) this.bind(plugin.fn.parameters[0].name, FASTIFY, child);
        if (plugin.fn.parameters[1]) this.bind(plugin.fn.parameters[1].name, options, child);
        if (!mounts.has(plugin.fn)) mounts.set(plugin.fn, []);
        mounts.get(plugin.fn).push({ prefix: mounted, context: child, overrun });
        visit(plugin.fn, child, mounted, parents, overrun);
      }
    };
    const context = { env: new Map(), chain: [], collect: false };
    this.remaining = 16000;
    this.stepsExhausted = false;
    if (root.parameters[0]) this.bind(root.parameters[0].name, this.serverOptions(root, context), context);
    const entryOverrun = this.stepsExhausted;
    this.remaining = 16000;
    this.stepsExhausted = false;
    this.seedSetup(root, context);
    visit(root, context, '', new Set(), entryOverrun || this.stepsExhausted);
    return mounts;
  }

  route(route, mounts) {
    if (MENU_PORTS.has(route.path)) return 'menu_dispatch';
    if (!this.bindings.files.has(route.file)) return 'outside_modules';
    const matches = [];
    let setupOverrun = false;
    let unresolvedOverrun = false;
    for (const node of this.bindings.registrations.get(route.file)) {
      const at = location(node);
      if (at.line < route.start_line || at.end_line > route.end_line) continue;
      const receiver = unwrapped(node.expression.expression);
      if (!ts.isIdentifier(receiver)) continue;
      const binding = this.bindings.symbol(receiver)?.valueDeclaration;
      if (!binding || !ts.isParameter(binding) || binding.parent.parameters[0] !== binding) continue;
      for (const mount of mounts.get(binding.parent) ?? []) {
        if (mount.prefixUnresolved) {
          unresolvedOverrun = true;
          continue;
        }
        const initial = { ...mount.context, env: new Map(mount.context.env), setupPoint: node };
        for (const context of this.registrationContexts(node, initial)) {
          const method = node.expression.name.text;
          const descriptor = method === 'route' ? this.value(node.arguments[0], context) : undefined;
          const registered = descriptor ? this.member(descriptor, 'method', context) : method.toUpperCase();
          const url = descriptor ? this.member(descriptor, 'url', context) : this.value(node.arguments[0], context);
          if (!(registered === route.method || Array.isArray(registered) && registered.includes(route.method))
            || typeof url !== 'string' || !url.startsWith('/')) continue;
          const fullPath = mount.prefix + (mount.prefix && url === '/' ? '' : url);
          if (MENU_PORTS.has(fullPath) && (route.path === url || route.path === fullPath)) return 'menu_dispatch';
          if (route.path !== fullPath) continue;
          const handler = descriptor ? this.member(descriptor, 'handler', context)
            : this.value(node.arguments.at(-1), context);
          if (mount.overrun) setupOverrun = true;
          matches.push({ handler, context });
        }
      }
    }
    // Discard setup-time evaluation. Only execution from the chosen handler
    // can contribute table operations to this route. A step-budget overrun is
    // the exception: every route under that mount keeps it.
    this.operations.clear();
    this.limits.clear();
    this.stepsExhausted = false;
    if (matches.length !== 1 || !matches[0].handler?.fn) {
      if (setupOverrun || unresolvedOverrun || this.overrunFiles.has(route.file)) this.limit('analysis_budget');
      return 'unresolved_registration';
    }
    this.invoke(matches[0].handler, [DATA, DATA], { chain: [], collect: true }, true);
    if (setupOverrun) this.limit('analysis_budget');
    return null;
  }
}

const { files, routes, tables } = JSON.parse(readFileSync(0, 'utf8'));
const bindings = new Bindings(files, tables);
console.log(JSON.stringify(routes.map((route) => {
  // Each route gets independent bindings at runtime as a handler may mutate
  // data captured by its plugin or the services passed in at registration.
  const trace = new RouteTrace(bindings);
  const mounts = trace.mountPlugins();
  trace.remaining = 16000;
  const status = trace.route(route, mounts);
  return { status, operations: [...trace.operations.values()], limits: [...trace.limits].sort() };
})));
