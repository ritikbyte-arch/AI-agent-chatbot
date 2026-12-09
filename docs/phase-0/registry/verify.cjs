const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const dir = __dirname;
const root = path.resolve(dir, "../../../.."); // docs/phase-0/registry inside HIS_AI_Agent
process.chdir(root);
const data = name => JSON.parse(fs.readFileSync(path.join(dir, name + ".json"), "utf8").replace(/^\uFEFF/, ""));
const backend = data("backend");
const frontend = data("frontend");
const sql = data("sql");
const evidence = row => {
  const {file, line} = row.source;
  assert.match(file, /^(HisWebApi|HIS_Frontend)\//);
  assert.ok(!/appsettings|\.env|node_modules/i.test(file));
  const lines = fs.readFileSync(file, "utf8").split(/\r?\n/);
  assert.ok(Number.isInteger(line) && line >= 1 && line <= lines.length, file + ":" + line);
  return lines[line - 1];
};
const unique = (rows, key) => assert.equal(new Set(rows.map(key)).size, rows.length);
for (const row of frontend.routeMap) assert.ok(evidence(row).includes(row.key), row.key);
for (const row of frontend.explicitRoutes) assert.match(evidence(row), /Route|path/);
for (const row of frontend.apiConstants) assert.ok(evidence(row).includes(row.key), row.key);
const endpointKeys = new Set(backend.endpoints.map(row => row.verb + " " + row.route));
for (const row of frontend.apiConstants) {
  for (const endpoint of row.staticPathMatches) assert.ok(endpointKeys.has(endpoint), endpoint);
}
const sqlNames = new Set(sql.definitions.map(row => row.name.toLowerCase()));
for (const row of backend.procedureCalls) {
  const defined = row.procedure ? sqlNames.has(row.procedure.split(".").at(-1).toLowerCase()) : null;
  assert.equal(row.definitionInRepo, defined, row.member);
}
for (const row of backend.endpoints) assert.ok(evidence(row).includes(row.action), row.action);
for (const row of backend.symbols) assert.ok(evidence(row).includes(row.name), row.name);
for (const row of backend.procedureCalls) assert.ok(evidence(row).includes("StoredProcedure") || evidence(row).includes("SqlCommand") || !!row.procedure, row.member);
for (const row of sql.definitions) assert.ok(evidence(row).includes(row.name), row.name);
unique(frontend.routeMap, row => row.key);
unique(backend.endpoints, row => [row.verb, row.route, row.source.file, row.source.line].join("|"));
assert.equal(new Set(backend.endpoints.map(row => row.controller)).size, 12);
for (const [key, component] of [["staff-chat","StaffChatPage"],["patient-registration","PatientRegistration"],["stock-receiving","StockReceiving"]]) {
  assert.equal(frontend.routeMap.find(row => row.key === key)?.component, component);
}
for (const [verb, route, action, repoMethod] of [
  ["GET","/api/Store/getStockReceivingDetails","GetStockReceivingDetails","GetStockReceivingDetails"],
  ["POST","/api/Store/postStockReceiving","PostStockReceiving","ChangeStockReceivingStatus"],
  ["GET","/api/Chat/getChatMessages","GetChatMessages","GetChatMessages"],
  ["POST","/api/Patient/createUpdatePatientMaster","CreateUpdatePatientMaster","CreateUpdatePatientMaster"],
  ["GET","/api/User/getUserTabAndSubMenuMapping","GetUserTabAndSubMenuMapping","GetUserTabAndSubMenuMapping"],
]) {
  const row = backend.endpoints.find(row => row.route === route && row.verb === verb);
  assert.equal(row?.action, action);
  assert.ok(row.authorizationAttributes.includes("Authorize"));
  assert.ok(row.repositoryReferences.some(ref => ref.endsWith("." + repoMethod)));
}
for (const [member, proc] of [
  ["GetStockReceivingDetails","S_GetStockReceivingDetails"],
  ["GetChatMessages","S_GetChatMessages"],
  ["GetPatientMaster","S_GetPatientMaster"],
]) assert.ok(backend.procedureCalls.some(row => row.member === member && row.procedure === proc));
assert.ok(sql.definitions.filter(row => row.name === "S_GetStockReceivingDetails").length > 1);
assert.ok(backend.symbols.some(row => row.name === "CreateUpdatePatientMasterRequest"));
assert.ok(backend.symbols.some(row => row.owner === "ChatHub" && row.name === "SendMessage"));
console.log(JSON.stringify({
  routes: frontend.routeMap.length, explicitRoutes: frontend.explicitRoutes.length,
  apiConstants: frontend.apiConstants.length, httpActions: backend.endpoints.length,
  symbols: backend.symbols.length, procedureCalls: backend.procedureCalls.length,
  dynamicCalls: backend.procedureCalls.filter(row => !row.procedure).length,
  sqlDefinitions: sql.definitions.length,
  uniqueSqlProcedures: new Set(sql.definitions.map(row => row.name.toLowerCase())).size,
  controllers: Object.fromEntries([...new Set(backend.endpoints.map(row => row.controller))].map(name => [name, backend.endpoints.filter(row => row.controller === name).length]))
}, null, 2));
