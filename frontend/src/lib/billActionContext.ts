export type BillActionContext = {
  issueSlug: string;
  billId: string;
  billNumber: string;
  billTitle: string;
};

export type BillChamber = 'house' | 'senate' | null;

const BILL_TYPE_LABELS: Record<string, string> = {
  hr: 'H.R.',
  s: 'S.',
  hjres: 'H.J.Res.',
  sjres: 'S.J.Res.',
  hconres: 'H.Con.Res.',
  sconres: 'S.Con.Res.',
  hres: 'H.Res.',
  sres: 'S.Res.',
};

function bounded(value: string | null, maxLength: number) {
  return (value || '').trim().slice(0, maxLength);
}

export function formatBillNumber(billType: string, billNumber: number | string) {
  const type = billType.trim().toLowerCase().replaceAll('.', '');
  const label = BILL_TYPE_LABELS[type] || billType.trim().toUpperCase();
  return `${label} ${billNumber}`.trim();
}

export function normalizeZip(value: string | null | undefined) {
  const digits = (value || '').replace(/\D/g, '').slice(0, 5);
  return digits.length === 5 ? digits : '';
}

export function buildRepresentativeLookupPath(context: BillActionContext, zip?: string) {
  const params = new URLSearchParams({
    issue: context.issueSlug,
    bill_id: context.billId,
    bill_number: context.billNumber,
    bill_title: context.billTitle,
  });
  const validZip = normalizeZip(zip);
  if (validZip) params.set('zip', validZip);
  return `/politics/find-rep?${params.toString()}`;
}

export function parseBillActionContext(params: URLSearchParams): BillActionContext | null {
  const issueSlug = bounded(params.get('issue'), 80);
  const billId = bounded(params.get('bill_id'), 100);
  const billNumber = bounded(params.get('bill_number'), 40);
  const billTitle = bounded(params.get('bill_title'), 500);
  if (!/^[a-z0-9-]+$/i.test(issueSlug)) return null;
  if (!/^[a-z0-9.-]+$/i.test(billId) || !billNumber) return null;
  return { issueSlug, billId, billNumber, billTitle };
}

export function billContextLabel(context: BillActionContext) {
  return context.billTitle ? `${context.billNumber} — ${context.billTitle}` : context.billNumber;
}

export function billChamber(context: BillActionContext | null): BillChamber {
  if (!context) return null;
  const stableId = context.billId.toLowerCase().replaceAll('.', '').replaceAll(' ', '');
  const number = context.billNumber.toLowerCase().replaceAll('.', '').replaceAll(' ', '');
  if (/^(hr|hjres|hconres|hres)\d/.test(stableId) || /^(hr|hjres|hconres|hres)\d/.test(number)) return 'house';
  if (/^(s|sjres|sconres|sres)\d/.test(stableId) || /^(s|sjres|sconres|sres)\d/.test(number)) return 'senate';
  return null;
}

function representativeChamber(value: string) {
  const chamber = value.toLowerCase();
  if (chamber.includes('senate') || chamber === 'upper') return 'senate';
  if (chamber.includes('house') || chamber === 'lower') return 'house';
  return null;
}

export function prioritizeRepresentativesForBill<T extends { chamber: string }>(representatives: T[], context: BillActionContext | null) {
  const priority = billChamber(context);
  if (!priority) return [...representatives];
  return representatives
    .map((representative, index) => ({ representative, index }))
    .sort((left, right) => {
      const leftRank = representativeChamber(left.representative.chamber) === priority ? 0 : 1;
      const rightRank = representativeChamber(right.representative.chamber) === priority ? 0 : 1;
      return leftRank - rightRank || left.index - right.index;
    })
    .map(({ representative }) => representative);
}
