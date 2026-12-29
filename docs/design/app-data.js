window.APPDATA = (function () {
  const GEN = [
    'Terms not otherwise defined in this Article have the meanings given in Article 1, Definitions, and in the Prime Contract, which is incorporated by reference.',
    'Consultant shall coordinate its services with Contractor’s schedule and attend progress meetings as reasonably requested by Contractor.',
    'The parties acknowledge that this Agreement was negotiated at arm’s length and shall not be construed against either party as drafter.'
  ];
  const FIND = [
    { id: 'f1', sev: 'High', cat: 'Liability', title: 'Indemnification', clause: '9.1', page: 18, sec: 'Article 9 — Indemnification', pre: '9.1 ',
      quote: 'Consultant shall defend, indemnify and hold harmless Contractor, Owner and their officers and employees from any and all claims, losses and expenses arising out of or related to the Work, regardless of whether caused in part by the negligence of an indemnified party.',
      post: ' This obligation includes reasonable attorneys’ fees and costs of litigation.',
      reason: 'Broad-form indemnity with an upfront duty to defend',
      dev: 'Requires us to defend and pay for claims even where the contractor is partly at fault. Our standard limits indemnity to losses caused by our own negligence and excludes a duty to defend, which professional liability insurance usually won’t cover.',
      sug: 'To the fullest extent permitted by law, Consultant shall indemnify and hold harmless Contractor from damages to the extent caused by the negligent acts, errors or omissions of Consultant in performing its professional services.',
      st: 'Colorado: C.R.S. § 13-21-111.5(6) voids construction-agreement indemnity for the indemnified party’s own negligence, so part of this clause may be unenforceable. Other states treat this differently.' },
    { id: 'f2', sev: 'High', cat: 'Payment', title: 'Pay-if-paid payment terms', clause: '5.4', page: 11, sec: 'Article 5 — Payment', pre: '5.4 Consultant shall submit monthly invoices for services performed. ',
      quote: 'Receipt of payment by Contractor from Owner is an express condition precedent to Contractor’s obligation to pay Consultant, and Consultant assumes the risk of Owner non-payment.',
      post: ' Payments shall be made without interest.',
      reason: 'Shifts the owner’s non-payment risk to us',
      dev: 'If the owner doesn’t pay the contractor, we may never be paid. Our standard is payment within 30 days of invoice; pay-when-paid with a 60-day outside date is the acceptable fallback.',
      sug: 'Contractor shall pay Consultant within 30 days of receipt of a proper invoice. If Contractor has not been paid by Owner, payment to Consultant shall be made no later than 60 days after invoice.',
      st: 'Enforceability varies by state. Colorado courts generally enforce pay-if-paid only when the condition is stated unambiguously, as it is here. Some states, such as New York and California, void these clauses.' },
    { id: 'f3', sev: 'High', cat: 'Standard of care', title: 'Standard of care', clause: '7.2', page: 15, sec: 'Article 7 — Standard of care', pre: '7.2 ',
      quote: 'Consultant warrants that its services shall be performed to the highest standards of the industry and that all deliverables shall be fit for their intended purpose.',
      post: ' Consultant shall re-perform any nonconforming services at no cost to Contractor.',
      reason: 'Turns the standard of care into a warranty',
      dev: '“Highest standards” and “fit for purpose” create a warranty beyond the ordinary professional standard of care. Warranties like this are typically excluded from professional liability coverage.',
      sug: 'Consultant shall perform its services consistent with the professional skill and care ordinarily provided by consultants practicing in the same or similar locality under the same or similar circumstances.', st: '' },
    { id: 'f4', sev: 'Medium', cat: 'Site conditions', title: 'Subsurface conditions', clause: '8.3', page: 15, sec: 'Article 8 — Site conditions', pre: '8.3 ',
      quote: 'Consultant accepts full responsibility for subsurface conditions encountered on the Project, including conditions between or beyond boring locations.',
      post: ' Consultant shall not be entitled to additional compensation for such conditions.',
      reason: 'We would own unknown ground conditions',
      dev: 'Conditions between borings can’t be known. Our standard says findings apply only at the locations explored, and differing site conditions are the owner’s risk.',
      sug: 'Consultant’s findings represent conditions at the specific locations and times explored. Conditions may vary between and beyond those locations, and Consultant is not responsible for conditions it could not reasonably observe.', st: '' },
    { id: 'f5', sev: 'Medium', cat: 'Insurance', title: 'Professional liability insurance', clause: '11.3', page: 21, sec: 'Article 11 — Insurance', pre: '11.3 ',
      quote: 'Consultant shall maintain professional liability insurance with limits of not less than $5,000,000 per claim and in the aggregate.',
      post: ' Certificates shall be delivered before commencing services.',
      reason: 'Above our $2M maximum limit',
      dev: 'Our playbook accepts up to $2M per claim. A $5M limit would need a project-specific policy and added premium.',
      sug: 'Consultant shall maintain professional liability insurance with limits of $2,000,000 per claim and in the aggregate.', st: '' },
    { id: 'f6', sev: 'Medium', cat: 'Termination', title: 'Termination for convenience', clause: '14.2', page: 27, sec: 'Article 14 — Termination', pre: '14.2 ',
      quote: 'Contractor may terminate this Agreement for convenience upon written notice, and Consultant shall be paid only for services completed as of the date of notice.',
      post: '',
      reason: 'No payment for wind-down costs',
      dev: 'Excludes payment for demobilization, lab testing already underway and reasonable termination expenses, which our standard includes.',
      sug: 'Contractor may terminate this Agreement for convenience upon seven (7) days’ written notice. Consultant shall be paid for services performed through the termination date, plus reasonable demobilization and termination expenses.', st: '' },
    { id: 'f7', sev: 'Medium', cat: 'Ownership', title: 'Ownership of documents and data', clause: '12.1', page: 21, sec: 'Article 12 — Ownership of documents', pre: '12.1 ',
      quote: 'All reports, boring logs, field data and other work product shall become the property of Contractor upon creation.',
      post: ' Consultant may retain copies for its records.',
      reason: 'Ownership transfers before we are paid',
      dev: 'Ownership transfers immediately, including raw field data. Our standard grants a license to use deliverables for this project once we’re paid in full.',
      sug: 'Upon full payment, Consultant grants Contractor a non-exclusive license to use the deliverables for this Project. Consultant retains ownership of its field data, methods and instruments of service.', st: '' },
    { id: 'f8', sev: 'Medium', cat: 'Disputes', title: 'Notice of claims', clause: '16.3', page: 31, sec: 'Article 16 — Claims', pre: '16.3 ',
      quote: 'Any claim by Consultant must be submitted in writing within seven (7) days of the event giving rise to the claim, or such claim shall be deemed waived.',
      post: '',
      reason: '7-day window; our minimum is 21 days',
      dev: 'A 7-day window is short enough to lose valid claims. Our minimum is 21 days from when we become aware of the event.',
      sug: 'Consultant shall give written notice of a claim within twenty-one (21) days after Consultant becomes aware of the event giving rise to the claim.', st: '' },
    { id: 'f9', sev: 'Low', cat: 'Disputes', title: 'Venue', clause: '18.2', page: 31, sec: 'Article 18 — Governing law and venue', pre: '18.2 ',
      quote: 'Any action arising under this Agreement shall be brought in the District Court for Arapahoe County, Colorado.',
      post: '',
      reason: 'Acceptable: in-state venue',
      dev: 'Venue is in Colorado, which is acceptable. Our preferred venue is the City and County of Denver.',
      sug: 'Any action arising under this Agreement shall be brought in the District Court for the City and County of Denver, Colorado.', st: '' },
    { id: 'f10', sev: 'Low', cat: 'Payment', title: 'Retainage', clause: '5.6', page: 11, sec: '', pre: '5.6 ',
      quote: 'Contractor may retain five percent (5%) of each progress payment until final acceptance of the Work by Owner.',
      post: '',
      reason: 'Matches our acceptable fallback',
      dev: 'We prefer no retainage on professional services. 5% is acceptable, but release here is tied to the owner’s final acceptance rather than completion of our services.',
      sug: 'Contractor may retain five percent (5%) of each progress payment until completion of Consultant’s services, to be released within 30 days thereafter.', st: '' },
    { id: 'f11', sev: 'Low', cat: 'General', title: 'Audit rights', clause: '13.4', page: 27, sec: 'Article 13 — Records and audit', pre: '13.4 ',
      quote: 'Contractor may audit Consultant’s project records for three (3) years after final payment.',
      post: '',
      reason: 'Within our standard',
      dev: 'Three years is within our standard. Consider limiting audits to normal business hours with 10 days’ notice.',
      sug: 'Upon ten (10) days’ written notice, Contractor may audit Consultant’s project records during normal business hours for three (3) years after final payment.', st: '' },
    { id: 'f12', sev: 'Low', cat: 'General', title: 'Assignment', clause: '19.1', page: 38, sec: 'Article 19 — General provisions', pre: '19.1 ',
      quote: 'Consultant shall not assign this Agreement without the prior written consent of Contractor.',
      post: '',
      reason: 'One-sided, low impact',
      dev: 'Only we need consent to assign. Our standard makes this mutual.',
      sug: 'Neither party shall assign this Agreement without the prior written consent of the other party, which shall not be unreasonably withheld.', st: '' },
    { id: 'm1', sev: 'Not found', cat: 'Liability', title: 'Limitation of liability', clause: '', page: 0, near: 18,
      reason: 'Expected clause not found',
      searched: 'Searched Articles 9, 10 and 17 and Exhibits A–D. No clause limits Consultant’s total liability.',
      dev: 'No clause caps our total liability. Our standard caps it at the greater of our fees or $1,000,000, which keeps exposure within insurance limits.',
      sug: 'Consultant’s total liability arising out of this Agreement, whether in contract, tort or otherwise, shall not exceed the greater of the fees paid to Consultant or $1,000,000.',
      st: 'Colorado generally enforces negotiated limitation of liability clauses between commercial parties, but not for willful or wanton conduct.' },
    { id: 'm2', sev: 'Not found', cat: 'Payment', title: 'Suspension for non-payment', clause: '', page: 0, near: 11,
      reason: 'Expected clause not found',
      searched: 'Searched Article 5 (Payment) and Article 14 (Termination). No right to suspend work for late payment.',
      dev: 'There’s no right to stop work if we aren’t paid. Our standard allows suspension on 7 days’ notice once payment is 30 days late.',
      sug: 'If payment is not received within 30 days of invoice, Consultant may suspend services upon seven (7) days’ written notice without liability for delay.', st: '' }
  ];
  const PAGES = [11, 15, 18, 21, 27, 31, 38];
  const INBOX = [
    { id: 'r3', name: 'Riverside_I-25_Subconsultant_Agreement_v3.pdf', type: 'PDF', sender: 'Kessler Builders', recv: 'Today, 8:14 AM', pages: 64, status: 'Queued', counts: null },
    { id: 'pl', name: 'Pueblo_Landfill_Cap_MSA.docx', type: 'DOCX', sender: 'Front Range Waste Authority', recv: 'Today, 7:52 AM', pages: 38, status: 'Reviewing', counts: null },
    { id: 'ar', name: 'Aurora_Reservoir_Geotech_Task_Order_07.pdf', type: 'PDF', sender: 'City of Aurora', recv: 'Yesterday, 3:20 PM', pages: 12, status: 'Queued', counts: null },
    { id: 'r2', name: 'Riverside_I-25_Subconsultant_Agreement_v2.pdf', type: 'PDF', sender: 'Kessler Builders', recv: 'Sep 22, 2026', pages: 61, status: 'Ready', counts: [1, 4, 4, 1] },
    { id: 'sr', name: 'Summit_Ridge_Subdivision_PSA_scan.pdf', type: 'SCAN', sender: 'Summit Ridge Partners', recv: 'Sep 19, 2026', pages: 22, status: 'Ready', counts: [1, 2, 3, 0] },
    { id: 'cd', name: 'CDOT_US-36_On-Call_Amendment_2.pdf', type: 'PDF', sender: 'Colorado DOT', recv: 'Sep 15, 2026', pages: 9, status: 'Ready', counts: [0, 1, 2, 0] },
    { id: 'lb', name: 'Larimer_Brownfield_Phase_II_Agreement.docx', type: 'DOCX', sender: 'Larimer County', recv: 'Sep 12, 2026', pages: 41, status: 'Ready', counts: [0, 3, 5, 1] }
  ];
  const MODES = [
    { t: 'General risk scan', d: 'Every clause checked against the playbook' },
    { t: 'Key commercial terms', d: 'Payment, insurance, termination and notice in one table' },
    { t: 'Compare two versions', d: 'What changed between drafts and why it matters' },
    { t: 'IP and ownership', d: 'Who owns reports, field data and drawings' },
    { t: 'Jurisdiction and disputes', d: 'Governing law, venue, claims and notice' }
  ];
  const PACKS = [
    { t: 'General risk', d: 'Indemnity, standard of care, liability' },
    { t: 'Payment', d: 'Payment timing, retainage, suspension' },
    { t: 'Environmental', d: 'Pollution liability, hazardous materials, permits' },
    { t: 'Transportation', d: 'DOT specifications, DBE goals, prevailing wage' },
    { t: 'Geotechnical', d: 'Subsurface conditions, boring disclaimers, reliance' }
  ];
  const CHANGES = [
    { id: 'c1', clause: '5.4', title: 'Payment', impact: 'High',
      v2: ['Contractor shall pay Consultant ', 'within forty-five (45) days after Contractor receives payment from Owner', '.'],
      v3: ['Contractor shall pay Consultant ', 'only after receipt of payment from Owner, which is an express condition precedent, and Consultant assumes the risk of Owner non-payment', '.'],
      explain: 'Changed from pay-when-paid (we’re paid within 45 days of the contractor being paid) to pay-if-paid. If the owner never pays, we may never be paid.' },
    { id: 'c2', clause: '9.1', title: 'Indemnification', impact: 'High',
      v2: ['Consultant shall indemnify and hold harmless Contractor from claims ', 'to the extent caused by the negligent acts or omissions of Consultant', '.'],
      v3: ['Consultant shall defend, indemnify and hold harmless Contractor from claims ', 'arising out of or related to the Work, regardless of whether caused in part by the negligence of an indemnified party', '.'],
      explain: 'Indemnity now covers claims we didn’t cause, and adds a duty to defend from the first day of a claim.' },
    { id: 'c3', clause: '11.3', title: 'Professional liability insurance', impact: 'Medium',
      v2: ['Consultant shall maintain professional liability insurance with limits of not less than ', '$2,000,000 per claim', '.'],
      v3: ['Consultant shall maintain professional liability insurance with limits of not less than ', '$5,000,000 per claim and in the aggregate', '.'],
      explain: 'Limit raised from $2M to $5M. This would need a project-specific policy and added premium.' },
    { id: 'c4', clause: '16.3', title: 'Notice of claims', impact: 'Medium',
      v2: ['Any claim by Consultant must be submitted in writing within ', 'twenty-one (21) days of the event giving rise to the claim', '.'],
      v3: ['Any claim by Consultant must be submitted in writing within ', 'seven (7) days of the event giving rise to the claim, or such claim shall be deemed waived', '.'],
      explain: 'Claim deadline cut from 21 to 7 days, and late claims are now waived entirely.' },
    { id: 'c5', clause: '18.2', title: 'Venue', impact: 'Low',
      v2: ['Any action arising under this Agreement shall be brought in the District Court for ', 'the City and County of Denver', ', Colorado.'],
      v3: ['Any action arising under this Agreement shall be brought in the District Court for ', 'Arapahoe County', ', Colorado.'],
      explain: 'Venue moved to a neighboring county court. Still in Colorado, so the practical impact is minor.' }
  ];
  const TERMS = [
    { term: 'Contract value', says: 'Not-to-exceed $1,240,000, time and materials, per the rate schedule in Exhibit B.', k: 'ok', note: '' },
    { term: 'Payment terms', says: 'Monthly invoices. Paid only after Contractor receives payment from Owner (pay-if-paid). No interest on late payment.', k: 'out', note: 'We require payment within 30 days' },
    { term: 'Retainage', says: '5% of each progress payment, held until Owner’s final acceptance of the Work.', k: 'fb', note: 'Release should be tied to our completion' },
    { term: 'Renewal', says: 'No automatic renewal. Ends at completion of Phase 2 services or December 31, 2028, whichever is first.', k: 'ok', note: '' },
    { term: 'Liability cap', says: 'Not found. Nothing limits Consultant’s total liability.', k: 'nf', note: 'Playbook cap: greater of fees or $1M' },
    { term: 'Insurance requirements', says: 'Professional liability $5M per claim and aggregate. General liability $2M per occurrence. Auto $1M. Workers’ compensation at statutory limits.', k: 'out', note: 'Professional liability above $2M maximum' },
    { term: 'Termination', says: 'Contractor may terminate for convenience on written notice, or for cause after a 7-day cure period. Consultant has no termination right.', k: 'fb', note: 'No wind-down costs; no right for us to terminate' },
    { term: 'Notice periods', says: 'Claims: 7 days, or waived. Default cure: 7 days. Notices by email and certified mail to the addresses in Article 20.', k: 'out', note: 'Claim notice below our 21-day minimum' },
    { term: 'Governing law', says: 'Colorado law. Venue in the District Court for Arapahoe County.', k: 'ok', note: '' }
  ];
  const TPL_STD = [
    { name: 'General risk scan', mode: 'General risk scan', fields: 7, updated: 'Sep 30, 2026' },
    { name: 'Key commercial terms', mode: 'Key commercial terms', fields: 5, updated: 'Sep 30, 2026' },
    { name: 'Compare two versions', mode: 'Compare two versions', fields: 4, updated: 'Aug 14, 2026' },
    { name: 'IP and ownership', mode: 'IP and ownership', fields: 5, updated: 'Aug 14, 2026' },
    { name: 'Jurisdiction and disputes', mode: 'Jurisdiction and disputes', fields: 5, updated: 'Jul 2, 2026' }
  ];
  const TPL_CUSTOM = [
    { name: 'CDOT on-call task orders', mode: 'Key commercial terms', owner: 'Priya Raman', updated: 'Oct 2, 2026' },
    { name: 'Environmental Phase II agreements', mode: 'General risk scan', owner: 'Sarah Nguyen', updated: 'Sep 19, 2026' },
    { name: 'Municipal water MSAs', mode: 'General risk scan', owner: 'Maya Chen', updated: 'Aug 28, 2026' }
  ];
  const PLAYBOOK = [
    { clause: 'Limitation of liability', pref: 'Greater of fees or $1M', fb: 'Greater of fees or $2M', red: 'No cap, or cap above $5M' },
    { clause: 'Payment terms', pref: 'Net 30 days from invoice', fb: 'Pay-when-paid, 60-day outside date', red: 'Pay-if-paid' },
    { clause: 'Suspension for non-payment', pref: 'After 30 days late, 7 days’ notice', fb: 'After 45 days late, 10 days’ notice', red: 'No suspension right' },
    { clause: 'Indemnity wording', pref: '“To the extent caused by” our negligence', fb: 'Mutual, in proportion to fault', red: 'Duty to defend, or “arising out of”' },
    { clause: 'Standard of care', pref: 'Ordinary professional skill and care', fb: '“Generally accepted practices”', red: '“Highest standard”, warranty, fit for purpose' },
    { clause: 'Professional liability insurance', pref: '$1M per claim', fb: '$2M per claim', red: 'Above $2M without a project policy' },
    { clause: 'General liability insurance', pref: '$1M per occurrence / $2M aggregate', fb: '$2M / $4M aggregate', red: 'Above $5M' },
    { clause: 'Notice of claims', pref: '30 days', fb: '21 days', red: 'Under 14 days' }
  ];
  const FOLDERS = [
    { id: 'q3', label: '2026 Q3', date: 'Sep 18, 2026', files: 14 },
    { id: 'q2', label: '2026 Q2', date: 'Jun 12, 2026', files: 11 },
    { id: 'q1', label: '2026 Q1', date: 'Mar 20, 2026', files: 12 },
    { id: 'q4', label: '2025 Q4', date: 'Dec 11, 2025', files: 13 }
  ];
  const DOCS = [
    { id: 'd1', f: 'q3', name: 'Minutes — Sep 18, 2026', short: 'Minutes Sep 18', type: 'Word', date: 'Sep 22, 2026', pages: 6, blurb: 'Minutes of the regular board meeting. Covers the Q3 financial report, the Peak Drilling Services acquisition, staffing and the Denver office lease.' },
    { id: 'd2', f: 'q3', name: 'Board pack — September 2026', short: 'Board pack Sep', type: 'PDF', date: 'Sep 11, 2026', pages: 48, blurb: 'Pre-read pack: CEO letter, financials, business line updates, safety dashboard and the acquisition proposal.' },
    { id: 'd3', f: 'q3', name: 'CFO report — Q3 2026', short: 'CFO report Q3', type: 'PDF', date: 'Sep 10, 2026', pages: 14, blurb: 'Revenue, backlog by business line, utilization, cash position and insurance renewals.' },
    { id: 'd4', f: 'q3', name: 'Peak Drilling acquisition memo', short: 'Acquisition memo', type: 'PDF', date: 'Sep 9, 2026', pages: 9, blurb: 'Rationale, valuation and integration plan for acquiring Peak Drilling Services.' },
    { id: 'd5', f: 'q3', name: 'Safety and quality dashboard — Q3', short: 'Safety dashboard Q3', type: 'Excel', date: 'Sep 10, 2026', pages: 3, blurb: 'Incident rates, near misses and quality review results by office.' },
    { id: 'd6', f: 'q2', name: 'Minutes — Jun 12, 2026', short: 'Minutes Jun 12', type: 'Word', date: 'Jun 17, 2026', pages: 5, blurb: 'Minutes covering Q2 results, the Denver office lease, insurance renewal and lab equipment.' },
    { id: 'd7', f: 'q2', name: 'Board pack — June 2026', short: 'Board pack Jun', type: 'PDF', date: 'Jun 5, 2026', pages: 44, blurb: 'Pre-read pack for the June meeting.' },
    { id: 'd8', f: 'q2', name: 'CFO report — Q2 2026', short: 'CFO report Q2', type: 'PDF', date: 'Jun 4, 2026', pages: 12, blurb: 'Q2 financial results, backlog and the professional liability renewal.' },
    { id: 'd9', f: 'q2', name: 'Risk register update — Q2', short: 'Risk register Q2', type: 'Excel', date: 'Jun 4, 2026', pages: 2, blurb: 'Enterprise risks with owners, ratings and mitigations.' },
    { id: 'd10', f: 'q1', name: 'Minutes — Mar 20, 2026', short: 'Minutes Mar 20', type: 'Word', date: 'Mar 25, 2026', pages: 5, blurb: 'Minutes covering the 2026 hiring plan and operating budget.' },
    { id: 'd11', f: 'q1', name: 'Board pack — March 2026', short: 'Board pack Mar', type: 'PDF', date: 'Mar 13, 2026', pages: 41, blurb: 'Pre-read pack for the March meeting.' },
    { id: 'd12', f: 'q1', name: '2026 budget — final', short: '2026 budget', type: 'Excel', date: 'Mar 12, 2026', pages: 4, blurb: 'Approved 2026 operating budget by office and business line.' },
    { id: 'd13', f: 'q4', name: 'Minutes — Dec 11, 2025', short: 'Minutes Dec 11', type: 'Word', date: 'Dec 16, 2025', pages: 6, blurb: 'Minutes covering year-end results and the draft strategic plan.' },
    { id: 'd14', f: 'q4', name: 'Board pack — December 2025', short: 'Board pack Dec', type: 'PDF', date: 'Dec 4, 2025', pages: 46, blurb: 'Pre-read pack for the December meeting.' },
    { id: 'd15', f: 'q4', name: 'Strategic plan 2026–2028 — draft', short: 'Strategic plan draft', type: 'PDF', date: 'Dec 1, 2025', pages: 22, blurb: 'Three-year plan focused on water resources and transportation growth.' }
  ];
  const CITES = {
    c1: { doc: 'd1', page: 3, pre: 'After discussion, the Board ', hl: 'approved the acquisition of Peak Drilling Services for $4.2M, subject to final due diligence', post: ', with closing targeted for Q1 2027.' },
    c2: { doc: 'd3', page: 2, pre: 'Backlog closed the quarter at ', hl: '$142.6M, up 9% from Q2', post: ', led by transportation and water resources.' },
    c3: { doc: 'd1', page: 5, pre: 'Management reported ', hl: 'utilization of 78% against a 75% target', post: '. Geotechnical staffing remains the main constraint on growth.' },
    c4: { doc: 'd6', page: 2, pre: 'The Board ', hl: 'deferred a decision on the Denver office lease', post: ' pending a comparison with a hybrid workplace option.' },
    c5: { doc: 'd8', page: 3, pre: 'Backlog stood at $131.0M. ', hl: 'The professional liability renewal came in 12% higher than the prior year', post: '.' },
    c6: { doc: 'd10', page: 2, pre: 'The Board ', hl: 'approved the 2026 hiring plan of 22 positions, including 9 geotechnical engineers', post: '.' },
    c7: { doc: 'd11', page: 7, pre: 'The firm entered the year with ', hl: 'backlog of $126.4M', post: ', consistent with plan.' },
    c8: { doc: 'd13', page: 2, pre: 'The Board ', hl: 'endorsed the draft 2026–2028 strategic plan', post: ', with emphasis on water resources and transportation.' },
    c9: { doc: 'd14', page: 5, pre: '', hl: 'Year-end backlog was $118.2M', post: ', up 6% on the prior year.' },
    c10: { doc: 'd1', page: 4, pre: '', hl: 'J. Whitaker to present the Denver lease versus hybrid workplace option at the December meeting', post: '.' },
    c11: { doc: 'd1', page: 4, pre: '', hl: 'T. Alvarez to report on geotechnical recruiting and retention by November 30', post: '.' },
    c12: { doc: 'd4', page: 1, pre: '', hl: 'Peak Drilling brings 6 rigs and 31 staff', post: ', reducing reliance on subcontracted drilling.' },
    c13: { doc: 'd1', page: 4, pre: '', hl: 'L. Ostrowski to circulate the Peak Drilling due diligence report by November 15', post: '.' }
  };
  const ANSWERS = {
    compare: { title: 'Here’s how the last four board meetings compare on backlog, staffing and major decisions.', sections: [
      { h: '2026 Q3 · Sep 18', b: [{ t: 'Backlog reached $142.6M, up 9% from Q2.', c: ['c2'] }, { t: 'Board approved acquiring Peak Drilling Services for $4.2M, subject to due diligence.', c: ['c1', 'c12'] }, { t: 'Utilization was 78%, above the 75% target. Geotechnical staffing is the main constraint.', c: ['c3'] }] },
      { h: '2026 Q2 · Jun 12', b: [{ t: 'Backlog was $131.0M. Professional liability renewal rose 12%.', c: ['c5'] }, { t: 'Decision on the Denver office lease was deferred.', c: ['c4'] }] },
      { h: '2026 Q1 · Mar 20', b: [{ t: 'The year started with $126.4M in backlog.', c: ['c7'] }, { t: 'Board approved the 2026 hiring plan: 22 positions, 9 of them geotechnical.', c: ['c6'] }] },
      { h: '2025 Q4 · Dec 11', b: [{ t: 'Year-end backlog was $118.2M.', c: ['c9'] }, { t: 'Board endorsed the draft 2026–2028 strategic plan.', c: ['c8'] }] }
    ], follow: ['Which decisions are still open?', 'Summarize last meeting', 'What changed since last meeting?'] },
    summary: { title: 'Summary of the September 18, 2026 board meeting.', sections: [
      { h: 'Decisions', b: [{ t: 'Approved acquiring Peak Drilling Services for $4.2M, subject to due diligence.', c: ['c1'] }, { t: 'Accepted the Q3 financial report, with backlog at $142.6M.', c: ['c2'] }] },
      { h: 'Action items', b: [{ t: 'James Whitaker to present the Denver lease versus hybrid option in December.', c: ['c10'] }, { t: 'Tom Alvarez to report on geotechnical recruiting by November 30.', c: ['c11'] }, { t: 'Linda Ostrowski to circulate the due diligence report by November 15.', c: ['c13'] }] },
      { h: 'Open questions', b: [{ t: 'Keep the Denver office lease, or move to a hybrid workplace?', c: ['c4'] }, { t: 'How will Peak Drilling’s 31 staff join the geotechnical group?', c: ['c12'] }] }
    ], follow: ['List open action items', 'Compare quarters'] },
    actions: { title: 'There are 5 open action items across the last two meetings.', sections: [
      { h: 'Open action items', b: [{ t: 'Denver lease versus hybrid workplace option — James Whitaker, due Dec 11. Carried over from June.', c: ['c10', 'c4'] }, { t: 'Geotechnical recruiting and retention report — Tom Alvarez, due Nov 30.', c: ['c11'] }, { t: 'Peak Drilling due diligence report — Linda Ostrowski, due Nov 15.', c: ['c13'] }, { t: 'Insurance broker review of the professional liability renewal — James Whitaker, due Oct 31. Carried over from June.', c: ['c5'] }] }
    ], follow: ['Summarize last meeting', 'Compare quarters'] },
    changed: { title: 'Here’s what changed between the June 12 and September 18 meetings.', sections: [
      { h: 'New', b: [{ t: 'Peak Drilling Services acquisition approved, subject to due diligence.', c: ['c1', 'c12'] }] },
      { h: 'Changed', b: [{ t: 'Backlog grew from $131.0M to $142.6M.', c: ['c5', 'c2'] }, { t: 'Utilization improved to 78%, above target.', c: ['c3'] }] },
      { h: 'Still open', b: [{ t: 'The Denver office lease decision moved to the December meeting.', c: ['c4', 'c10'] }] }
    ], follow: ['List open action items', 'Compare quarters'] }
  };
  const PROMPTS = [
    { t: 'Summarize last meeting', d: 'Decisions, actions and open questions from Sep 18' },
    { t: 'List open action items', d: 'Everything still open, with owners and due dates' },
    { t: 'Compare quarters', d: 'Backlog, staffing and decisions across four meetings' },
    { t: 'What changed since last meeting', d: 'New, changed and still-open items since June' }
  ];
  const MEETINGS = {
    q3: { title: 'Board meeting — Sep 18, 2026', meta: '14 documents · Minutes approved Sep 22, 2026',
      decisions: ['Approved acquiring Peak Drilling Services for $4.2M, subject to due diligence', 'Accepted the Q3 2026 financial report', 'Approved bidding the CDOT on-call renewal for 2027–2029'],
      actions: [{ t: 'Present Denver lease versus hybrid workplace option', o: 'James Whitaker', d: 'Dec 11, 2026' }, { t: 'Report on geotechnical recruiting and retention', o: 'Tom Alvarez', d: 'Nov 30, 2026' }, { t: 'Circulate Peak Drilling due diligence report', o: 'Linda Ostrowski', d: 'Nov 15, 2026' }],
      open: ['Keep the Denver office lease, or move to a hybrid workplace?', 'How will Peak Drilling staff join the geotechnical group?'] },
    q2: { title: 'Board meeting — Jun 12, 2026', meta: '11 documents · Minutes approved Jun 17, 2026',
      decisions: ['Deferred the Denver office lease decision', 'Approved $380K for a new geotechnical lab triaxial testing system'],
      actions: [{ t: 'Insurance broker review of professional liability renewal', o: 'James Whitaker', d: 'Oct 31, 2026' }, { t: 'Draft acquisition criteria', o: 'Linda Ostrowski', d: 'Sep 1, 2026' }],
      open: ['Can the premium increase be offset with higher deductibles?'] },
    q1: { title: 'Board meeting — Mar 20, 2026', meta: '12 documents · Minutes approved Mar 25, 2026',
      decisions: ['Approved the 2026 hiring plan of 22 positions', 'Approved the 2026 operating budget'],
      actions: [{ t: 'Launch campus recruiting for geotechnical roles', o: 'Tom Alvarez', d: 'Apr 30, 2026' }],
      open: ['Is a 75% utilization target realistic during the hiring ramp-up?'] },
    q4: { title: 'Board meeting — Dec 11, 2025', meta: '13 documents · Minutes approved Dec 16, 2025',
      decisions: ['Endorsed the draft 2026–2028 strategic plan', 'Approved the year-end bonus pool'],
      actions: [{ t: 'Finalize strategic plan with business line targets', o: 'Linda Ostrowski', d: 'Mar 20, 2026' }],
      open: ['Which markets should the firm prioritize for acquisitions?'] }
  };
  const ACTIONS = [
    { t: 'Present Denver lease versus hybrid workplace option', o: 'James Whitaker', s: 'Carried over', first: 'Jun 12, 2026', last: 'Sep 18, 2026', due: 'Dec 11, 2026' },
    { t: 'Report on geotechnical recruiting and retention', o: 'Tom Alvarez', s: 'New', first: 'Sep 18, 2026', last: 'Sep 18, 2026', due: 'Nov 30, 2026' },
    { t: 'Circulate Peak Drilling due diligence report', o: 'Linda Ostrowski', s: 'New', first: 'Sep 18, 2026', last: 'Sep 18, 2026', due: 'Nov 15, 2026' },
    { t: 'Insurance broker review of professional liability renewal', o: 'James Whitaker', s: 'Carried over', first: 'Jun 12, 2026', last: 'Sep 18, 2026', due: 'Oct 31, 2026' },
    { t: 'Update risk register for climate-related project risks', o: 'Sarah Nguyen', s: 'Carried over', first: 'Mar 20, 2026', last: 'Sep 18, 2026', due: 'Dec 11, 2026' },
    { t: 'Draft acquisition criteria', o: 'Linda Ostrowski', s: 'Closed', first: 'Jun 12, 2026', last: 'Sep 18, 2026', due: 'Sep 1, 2026' },
    { t: 'Launch campus recruiting for geotechnical roles', o: 'Tom Alvarez', s: 'Closed', first: 'Mar 20, 2026', last: 'Jun 12, 2026', due: 'Apr 30, 2026' },
    { t: 'Finalize strategic plan with business line targets', o: 'Linda Ostrowski', s: 'Closed', first: 'Dec 11, 2025', last: 'Mar 20, 2026', due: 'Mar 20, 2026' }
  ];
  const USERS = [
    { n: 'Maya Chen', e: 'maya.chen@ctleng.com', role: 'Admin', title: 'Contracts manager', st: 'Active', last: 'Now' },
    { n: 'Tom Alvarez', e: 'tom.alvarez@ctleng.com', role: 'Reviewer', title: 'Senior geotechnical engineer', st: 'Active', last: 'Today' },
    { n: 'Priya Raman', e: 'priya.raman@ctleng.com', role: 'Reviewer', title: 'Project manager, transportation', st: 'Active', last: 'Yesterday' },
    { n: 'Sarah Nguyen', e: 'sarah.nguyen@ctleng.com', role: 'Reviewer', title: 'Environmental group lead', st: 'Active', last: 'Oct 9' },
    { n: 'Linda Ostrowski', e: 'linda.ostrowski@ctleng.com', role: 'Board member', title: 'Board chair', st: 'Active', last: 'Today' },
    { n: 'James Whitaker', e: 'james.whitaker@ctleng.com', role: 'Board member', title: 'Chief financial officer', st: 'Active', last: 'Oct 12' },
    { n: 'David Brennan', e: 'david.brennan@ctleng.com', role: 'Board member', title: 'Independent director', st: 'Active', last: 'Sep 30' }
  ];
  const LOG = [
    { w: 'Today, 9:42 AM', who: 'Linda Ostrowski', a: 'Asked a question', d: 'Searched 2026 Q3, 2026 Q2' },
    { w: 'Today, 9:40 AM', who: 'Linda Ostrowski', a: 'Opened document', d: 'Minutes — Sep 18, 2026' },
    { w: 'Today, 6:00 AM', who: 'System', a: 'Synced folders', d: '3 added, 1 skipped' },
    { w: 'Yesterday, 4:30 PM', who: 'James Whitaker', a: 'Exported summary', d: 'Board meeting — Sep 18, 2026' },
    { w: 'Oct 12, 11:05 AM', who: 'Maya Chen', a: 'Changed access', d: 'David Brennan: removed 2025 Q4' },
    { w: 'Oct 12, 10:58 AM', who: 'David Brennan', a: 'Asked a question', d: 'Searched 2026 Q3' }
  ];
  const CHECKS = [
    { id: 'p1', pack: 'General risk', t: 'Standard of care', res: 'issue', fid: 'f3', note: '§7.2 says “highest standards” and “fit for intended purpose”, which reads as a warranty.', text: 'Analyze this contract for clauses related to the Standard of Care. Ensure the language does not elevate our duty to a guarantee, warranty, or \'highest standard,\' but instead reflects the standard of professional skill and care ordinarily provided by similar firms practicing under similar circumstances.' },
    { id: 'p2', pack: 'General risk', t: 'Limitation of liability', res: 'missing', fid: 'm1', note: 'No liability cap anywhere in the agreement, and no waiver of consequential damages.', text: 'Identify the Limitation of Liability (LoL) clause. If missing, draft an LoL clause capping our liability at a specific dollar amount (e.g., $50,000) or our total fee, whichever is greater. If an LoL exists, flag whether it includes waivers for consequential damages.' },
    { id: 'p3', pack: 'General risk', t: 'Indemnification', res: 'issue', fid: 'f1', note: '§9.1 adds an upfront duty to defend and covers claims beyond our share of negligence.', text: 'Review the Indemnification section. Flag any language requiring us to defend the Client against third-party claims prior to a legal determination of our negligence. Ensure our duty to indemnify is strictly limited to our comparative percentage of negligence.' },
    { id: 'p4', pack: 'General risk', t: 'Ownership of documents', res: 'issue', fid: 'f7', note: '§12.1 transfers ownership of reports and field data to Contractor on creation.', text: 'Scan for Ownership of Documents or intellectual property clauses. Ensure we retain copyright over all drawings, models (BIM), and reports, granting the client only a non-exclusive license to use them solely for this specific project.' },
    { id: 'p5', pack: 'Environmental', t: 'Hazardous materials status', res: 'ok', fid: '', note: '§10.2 states Consultant is not a generator, arranger or operator of hazardous substances.', text: 'Identify any clauses that define or shift liability for Hazardous Materials or Pollutants. Ensure the contract explicitly states that the Consultant is not an \'owner,\' \'operator,\' \'generator,\' or \'arranger\' of hazardous substances found on-site.' },
    { id: 'p6', pack: 'Environmental', t: 'Pre-existing site conditions', res: 'issue', fid: 'f4', note: '§8.3 puts all subsurface conditions on us, including undisclosed contamination.', text: 'Scan for Pre-existing Site Conditions. Draft language ensuring the Client retains all liability for existing subterranean contamination, and that we are indemnified against claims arising from the inadvertent disturbance or release of undisclosed pollutants, provided we follow the Standard of Care.' },
    { id: 'p7', pack: 'Environmental', t: 'Regulatory compliance and permitting', res: 'na', fid: '', note: 'Scope doesn’t include preparing permit applications.', text: 'Review provisions regarding Regulatory Compliance and Permitting. Clarify that while we assist in preparing permit applications, the Client is ultimately responsible for securing permits and ensuring final project compliance with environmental agencies.' },
    { id: 'p8', pack: 'Transportation', t: 'Third-party beneficiaries', res: 'ok', fid: '', note: '§19.6 states there are no third-party beneficiaries.', text: 'Check for Third-Party Beneficiary clauses. Ensure the contract explicitly states that there are no third-party beneficiaries (such as commuters, local residents, or contractors), and that our liability extends only to the signing Client.' },
    { id: 'p9', pack: 'Transportation', t: 'Design standard and code changes', res: 'ok', fid: '', note: '§7.5 fixes CDOT design criteria as of the 90% design submittal.', text: 'Analyze the Design Standard and Code Compliance sections. Ensure we are not penalized for retroactive changes to Department of Transportation (DOT) design manuals or local zoning codes that occur after our design phase is finalized.' },
    { id: 'p10', pack: 'Transportation', t: 'Right-of-way and site access', res: 'ok', fid: '', note: '§6.2 makes Contractor responsible for access and easements before field work starts.', text: 'Look for Right-of-Way (ROW) and Site Access responsibilities. Verify that the Client is solely responsible for acquiring easements and legal access to all transportation corridors before we are required to begin field surveys or traffic counts.' },
    { id: 'p11', pack: 'Geotechnical', t: 'Differing site conditions', res: 'issue', fid: 'f4', note: '§8.3 denies any fee or schedule adjustment when conditions differ.', text: 'Analyze the contract for a Differing Site Conditions (Changed Conditions) clause. Ensure it allows for an equitable adjustment of our fee and schedule if actual subsurface conditions (e.g., rock depth, groundwater levels) differ from what was reasonably anticipated.' },
    { id: 'p12', pack: 'Geotechnical', t: 'Subsurface exploration disclaimer', res: 'missing', fid: 'f4', note: 'No disclaimer that boring results apply only at the locations explored.', text: 'Draft or review a Subsurface Exploration Disclaimer. Ensure the text states that our borings and soil samples provide an indication of subsurface conditions only at those specific locations, and that conditions between borings may vary significantly.' },
    { id: 'p13', pack: 'Geotechnical', t: 'Underground utilities (811)', res: 'ok', fid: '', note: '§6.4 assigns utility locating to Contractor through Colorado 811.', text: 'Review the scope regarding Underground Utility Utilities (One-Call/811). Ensure the Client or public locator is responsible for accurately marking all utilities, and that we are held harmless for damage to unmarked or incorrectly marked subterranean lines.' },
    { id: 'p14', pack: 'Payment', t: 'Payment terms', res: 'issue', fid: 'f2', note: '§5.4 is pay-if-paid. Payment should be due within 30 days of invoice.', text: 'Examine the Payment Terms. Flag any \'Pay-When-Paid\' or \'Pay-If-Paid\' clauses. Draft a modification stating that our payment is due within 30 days of invoice submittal, regardless of when the Client receives payment from the owner or lender.' },
    { id: 'p15', pack: 'Payment', t: 'Suspension for non-payment', res: 'missing', fid: 'm2', note: 'No right to stop work or withhold deliverables for late payment.', text: 'Review the Suspension and Termination for Non-Payment clause. Ensure we have the explicit right to stop all work (including withholding deliverables/reports) if invoices remain unpaid past 45 days, without being held in breach of contract.' }
  ];
  const FRAMEWORKS = [
    { name: 'General risk scan', role: 'Senior construction attorney', task: 'Using the transaction context, check spelling and defined terms, flag clauses unfavorable to CTL against the playbook, and assess overall risk.', output: 'Issues table and risk summary' },
    { name: 'Key commercial terms', role: 'Corporate associate', task: 'Extract the essential commercial terms, including pricing, renewal and liability caps, and highlight non-standard deviations from market terms.', output: 'Two-column table' },
    { name: 'Compare two versions', role: 'Transactional attorney', task: 'Identify every substantive change between the two contract versions and assess the impact of each on CTL.', output: 'Change list with impact' },
    { name: 'IP and ownership', role: 'Technology and IP transactions lawyer', task: 'Audit ownership of work product, license scope and assignment traps, and rank the top IP risks.', output: 'Ownership audit and top risks' },
    { name: 'Jurisdiction and disputes', role: 'Litigation attorney', task: 'Analyze governing law, venue and dispute resolution rules, and draft a balanced fallback clause.', output: 'Analysis and fallback clause' }
  ];
  const SUMMARY = { level: 'High risk', text: 'Three terms push risk well past the CTL standard: broad-form indemnity with a duty to defend, pay-if-paid, and a warranty-level standard of care. The agreement also has no liability cap and no right to suspend for non-payment. Negotiate these before signing.' };
  const IPAUDIT = [
    { area: 'Ownership of deliverables', says: '§12.1: reports, drawings and other work product become Contractor’s property on creation.', k: 'out', note: 'Grant a license instead, on full payment' },
    { area: 'Field data and boring logs', says: '§12.1 includes raw field data and boring logs in the transfer.', k: 'out', note: 'CTL keeps ownership of raw data' },
    { area: 'License scope', says: 'No license terms. Contractor and Owner may use deliverables for any purpose.', k: 'fb', note: 'Limit use to this project' },
    { area: 'Assignment of improvements', says: '§12.3: Consultant assigns all improvements to its methods, software and templates developed during the Work.', k: 'out', note: 'Assignment trap: covers our tools, not just deliverables' },
    { area: 'Pre-existing IP', says: 'No carve-out for CTL’s pre-existing methods and instruments of service.', k: 'fb', note: 'Add a background IP carve-out' },
    { area: 'Reuse and modification', says: 'No release if Owner reuses or modifies deliverables on other projects.', k: 'fb', note: 'Add a reuse disclaimer and indemnity' },
    { area: 'Confidentiality', says: '§13.2: mutual confidentiality for 3 years after completion.', k: 'ok', note: '' }
  ];
  const IPTOP = [
    '§12.3 assigns improvements to our own methods and software, which could hand over tools we use on every project.',
    'Raw field data and boring logs transfer on creation, before we are paid.',
    'There is no reuse disclaimer, so we carry liability if the Owner reuses our reports on another site.'
  ];
  const JURIS = [
    { area: 'Governing law', says: 'Colorado law (§18.1).', k: 'ok', note: '' },
    { area: 'Venue', says: 'District Court for Arapahoe County (§18.2).', k: 'fb', note: 'Preferred: City and County of Denver' },
    { area: 'Dispute process', says: 'No negotiation or mediation step. Claims go straight to litigation.', k: 'fb', note: 'Add negotiation, then mediation' },
    { area: 'Notice of claims', says: '7 days from the event, or the claim is waived (§16.3).', k: 'out', note: 'Minimum 21 days' },
    { area: 'Owner dispute flow-down', says: '§16.5: Consultant is bound by the outcome of any Owner–Contractor dispute, whether or not it took part.', k: 'out', note: 'Bound only with notice and a chance to take part' },
    { area: 'Attorneys’ fees', says: 'Contractor recovers fees if it prevails, with no reciprocal right (§18.4).', k: 'out', note: 'Make it mutual' },
    { area: 'Jury waiver', says: 'Mutual jury trial waiver (§18.3).', k: 'ok', note: '' }
  ];
  const JURISFB = 'The parties shall first attempt to resolve any dispute through good-faith negotiation between senior representatives within thirty (30) days of written notice. Any dispute not so resolved shall be submitted to non-binding mediation in Denver, Colorado, before either party commences litigation. Any action shall be brought in the District Court for the City and County of Denver. Consultant shall be bound by the outcome of a dispute between Owner and Contractor only to the extent Consultant received timely notice and a reasonable opportunity to participate. The prevailing party in any action shall be entitled to its reasonable attorneys’ fees.';
  return { IPAUDIT, IPTOP, JURIS, JURISFB, CHECKS, FRAMEWORKS, SUMMARY, GEN, FIND, PAGES, INBOX, MODES, PACKS, CHANGES, TERMS, TPL_STD, TPL_CUSTOM, PLAYBOOK, FOLDERS, DOCS, CITES, ANSWERS, PROMPTS, MEETINGS, ACTIONS, USERS, LOG };
})();
