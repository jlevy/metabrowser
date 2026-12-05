import fs from 'node:fs';
import path from 'node:path';
import {inspectCampaign} from './contract.mjs';
const [root,rawExit,rawDetach,rawDisplay]=process.argv.slice(2);
const input_exit_code=Number(rawExit),detach_code=Number(rawDetach),display_cleanup_code=Number(rawDisplay);
let coverage_verified=false,end_code=2,coverage_errors=[];
try{const campaign=JSON.parse(fs.readFileSync(path.join(root,'campaign/campaign.json'))),inspection=inspectCampaign(campaign);coverage_verified=inspection.errors.length===0&&inspection.pairs.length===12;coverage_errors=inspection.errors;end_code=campaign.final_chrome_verified===true?0:2;}catch(error){coverage_errors=[String(error.message)];}
const exit_code=input_exit_code===0&&detach_code===0&&display_cleanup_code===0&&end_code===0&&coverage_verified?0:2;
fs.writeFileSync(path.join(root,'host-finalization.json'),JSON.stringify({exit_code,input_exit_code,end_code,detach_code,display_cleanup_code,coverage_verified,coverage_errors},null,2)+'\n');
process.exitCode=exit_code;
