export const GUESTS_CSV_TEMPLATE = `Family,Full Name,Family Side,Age Group,RSVP Status,Mobility Need,Community,Languages,Gender,Relation,Womenizer
Sharma, Ramesh Sharma,bride,senior,confirmed,none,North Indian,"Hindi, English",male,uncle,no
Sharma, Anita Sharma,bride,adult,uncertain,none,North Indian,Hindi,female,cousin,no
Verma, Deepak Verma,groom,adult,confirmed,wheelchair,North Indian,Hindi,male,uncle,no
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
