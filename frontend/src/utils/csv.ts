export const GUESTS_CSV_TEMPLATE = `family,name,age,uncertain,wheelchair
Sharma,Ramesh Sharma,72,yes,no
Sharma,Anita Sharma,45,no,no
Verma,Deepak Verma,38,no,no
`;

export function downloadGuestsCsvTemplate(): void {
  const blob = new Blob([GUESTS_CSV_TEMPLATE], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = 'guests-template.csv';
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}
