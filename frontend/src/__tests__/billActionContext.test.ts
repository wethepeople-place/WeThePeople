import { describe, expect, it } from 'vitest';

import {
  buildRepresentativeLookupPath,
  parseBillActionContext,
  prioritizeRepresentativesForBill,
  type BillActionContext,
} from '../lib/billActionContext';

const houseBill: BillActionContext = {
  issueSlug: 'immigration',
  billId: 'hr1158-119',
  billNumber: 'H.R. 1158',
  billTitle: 'Unaccompanied Children Protection and Accountability Act',
};

describe('bill representative journey context', () => {
  it('builds a durable shareable link with stable bill identity and a valid ZIP', () => {
    expect(buildRepresentativeLookupPath(houseBill, '21136')).toBe(
      '/politics/find-rep?issue=immigration&bill_id=hr1158-119&bill_number=H.R.+1158&bill_title=Unaccompanied+Children+Protection+and+Accountability+Act&zip=21136',
    );
    expect(buildRepresentativeLookupPath(houseBill, 'not-a-zip')).not.toContain('zip=');
  });

  it('parses bill context only when the issue, stable bill ID, and bill number are present', () => {
    const path = buildRepresentativeLookupPath(houseBill, '21136');
    expect(parseBillActionContext(new URL(path, 'https://app.wethepeople.place').searchParams)).toEqual(houseBill);
    expect(parseBillActionContext(new URLSearchParams('issue=immigration'))).toBeNull();
    expect(parseBillActionContext(new URLSearchParams('issue=immigration&bill_id=%3Cscript%3E&bill_number=H.R.+1'))).toBeNull();
  });

  it('puts the relevant chamber first while retaining every federal representative', () => {
    const representatives = [
      { chamber: 'senate', name: 'Senator one' },
      { chamber: 'house', name: 'House member' },
      { chamber: 'senate', name: 'Senator two' },
    ];
    expect(prioritizeRepresentativesForBill(representatives, houseBill).map((item) => item.name)).toEqual([
      'House member', 'Senator one', 'Senator two',
    ]);
    expect(prioritizeRepresentativesForBill(representatives, { ...houseBill, billId: 's42-119', billNumber: 'S. 42' }).map((item) => item.name)).toEqual([
      'Senator one', 'Senator two', 'House member',
    ]);
  });

  it('preserves the existing order for the generic issue journey without a bill', () => {
    const representatives = [{ chamber: 'senate', name: 'First' }, { chamber: 'house', name: 'Second' }];
    expect(prioritizeRepresentativesForBill(representatives, null)).toEqual(representatives);
  });
});
