export const GUESTS_CSV_TEMPLATE = `Full Name,Family Side,Age Group,RSVP Status,Mobility Need
Ramesh Sharma,bride,senior,confirmed,none
Anita Sharma,bride,adult,uncertain,none
Deepak Verma,groom,adult,confirmed,wheelchair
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
