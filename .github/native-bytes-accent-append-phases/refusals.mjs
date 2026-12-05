const INFRASTRUCTURE=new Set(['chrome_identity_or_startup','chrome_cleanup','chrome_receipt_retention']);
export function captureRefusal(error){return{fatal:true,kind:INFRASTRUCTURE.has(error?.infrastructure_kind)?error.infrastructure_kind:'unverified_capture_failure',error:String(error?.stack??error)};}
export function stopRemaining(campaign,error){campaign.integrity_ok=false;campaign.stop_reason=String(error?.stack??error);for(const unit of campaign.units)for(const arm of unit.arms)if(arm.status==='not-run')arm.not_run_reason='stopped_after_infrastructure_or_admission_refusal';}
