const fs=require("node:fs"),vm=require("node:vm"),assert=require("node:assert/strict"),path=require("node:path");
const file=process.argv[2]||path.resolve(__dirname,"../eduedge/public/js/eduedge_home/EduEdgeHome.vue");
const script=fs.readFileSync(file,"utf8").match(/<script>([\s\S]*?)<\/script>/)[1].replace(/import \{[^}]+\} from "[^"]+";/,"").replace("export default {","globalThis.component = {");
let calls=[],reloads=0,loads=0;
const frappe={boot:{processedge_shared_branch_context:{enabled:true,managed_products:["eduedge"]}},call:async(...args)=>calls.push(args)};
const c={frappe,window:{location:{reload:()=>reloads++}},openEduEdgeRoute(){},EDUEDGE_MENU_ITEMS:[],__:x=>x};vm.runInNewContext(script,c);
const instance={selectedBranch:"PBCQ-HQ",context:{all_branches_key:"ALL"},loadContext:()=>{loads++}};
(async()=>{await c.component.methods.switchBranch.call(instance);assert.equal(calls.length,1);assert.equal(calls[0][1].branch,"PBCQ-HQ");assert.equal(reloads,1);assert.equal(loads,0);frappe.boot.processedge_shared_branch_context.enabled=false;await c.component.methods.switchBranch.call(instance);assert.equal(reloads,1);assert.equal(loads,1);console.log("BC4D_EDU_NATIVE_COMPATIBILITY_PASS")})().catch(e=>{console.error(e);process.exitCode=1});