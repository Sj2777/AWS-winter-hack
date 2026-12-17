import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { renderApp } from './testUtils';

describe('Organiser QR & Public Attendee Dashboard', () => {
  it('opens the scannable QR modal with WhatsApp invites from the event workspace', async () => {
    const user = userEvent.setup();
    renderApp(['/events/e_9f2c1a7b/setup']);

    expect(
      await screen.findByRole('heading', { name: 'Fictional Winter Wedding' }),
    ).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /guest qr & live view/i }));
    expect(await screen.findByRole('heading', { name: 'Guest QR Check-In' })).toBeInTheDocument();
    expect(screen.getByAltText('QR code for Fictional Winter Wedding')).toBeInTheDocument();
    expect(screen.getByText('e_9f2c1a7b')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /open guest dashboard/i })).toHaveAttribute(
      'href',
      '/attend/e_9f2c1a7b',
    );

    // Automated WhatsApp invites batch trigger
    await user.click(screen.getByRole('button', { name: /send all invites/i }));
    expect(screen.getByText(/automated whatsapp invites \(10\/10 sent\)/i)).toBeInTheDocument();
  });

  it('allows entering an event code on the landing page to reach the attendee RSVP without login', async () => {
    const user = userEvent.setup();
    sessionStorage.setItem('sss_mock_signed_in', 'false');
    renderApp(['/']);

    const codeInput = await screen.findByLabelText(/enter event code/i);
    await user.type(codeInput, '9f2c1a7b');
    await user.click(screen.getByRole('button', { name: /join with code/i }));

    expect(
      await screen.findByRole('heading', { name: 'Fictional Winter Wedding' }),
    ).toBeInTheDocument();
    expect(screen.getByText(/whatsapp invite rsvp/i)).toBeInTheDocument();
    sessionStorage.removeItem('sss_mock_signed_in');
  });

  it('completes WhatsApp QR RSVP (side, relation, family) -> wheelchair constraint -> seating & halls', async () => {
    const user = userEvent.setup();
    sessionStorage.setItem('sss_mock_signed_in', 'false');
    renderApp(['/attend/e_9f2c1a7b']);

    expect(
      await screen.findByRole('heading', { name: 'Fictional Winter Wedding' }),
    ).toBeInTheDocument();

    // Step 1: Name, Bride/Bridegroom side, Relation, Family member
    await user.type(screen.getByLabelText(/your full name/i), 'Rohan Gupta');
    await user.click(screen.getByRole('button', { name: /bridegroom's side/i }));
    await user.selectOptions(screen.getByLabelText(/relation with/i), 'Cousin');

    await user.type(screen.getByLabelText(/family member name/i), 'Dadi Gupta');
    const memberAgeInput = screen.getByLabelText(/^age$/i);
    await user.clear(memberAgeInput);
    await user.type(memberAgeInput, '76');
    await user.click(screen.getByRole('button', { name: /add member/i }));

    await user.click(screen.getByRole('button', { name: /continue to comfort/i }));

    // Step 2: Constraints (wheelchair for Dadi Gupta)
    expect(
      await screen.findByText(/does anyone in your family need special seating/i),
    ).toBeInTheDocument();
    const wheelchairCheckboxes = screen.getAllByLabelText(/wheelchair access/i);
    await user.click(wheelchairCheckboxes[1]!);
    await user.click(screen.getByRole('button', { name: /confirm rsvp & view seating/i }));

    // Step 3: Personalized seating arrangements, timetable & 3 halls
    expect(
      await screen.findByRole('heading', { name: 'Welcome, Rohan Gupta' }),
    ).toBeInTheDocument();
    expect(screen.getByText(/bridegroom's side · cousin/i)).toBeInTheDocument();
    expect(screen.getByText('Event Timetable')).toBeInTheDocument();
    expect(screen.getByText('Happening now')).toBeInTheDocument();
    expect(screen.getByText(/venue halls \(3\)/i)).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Garden Lawn' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Grand Mandap Hall' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Royal Banquet Hall' })).toBeInTheDocument();
    expect(screen.getByText(/rohan gupta \(you\)/i)).toBeInTheDocument();

    // Dynamic live phase switch
    await user.selectOptions(screen.getByLabelText(/live phase/i), 'sch_dinner');
    expect(
      await screen.findByRole('heading', { name: /royal banquet hall — winter dinner/i }),
    ).toBeInTheDocument();

    sessionStorage.removeItem('sss_mock_signed_in');
  }, 15000);
});
