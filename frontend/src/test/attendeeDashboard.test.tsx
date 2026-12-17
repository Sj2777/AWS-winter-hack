import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { renderApp } from './testUtils';

describe('Organiser QR & Public Attendee Dashboard', () => {
  it('opens the scannable QR modal from the event workspace', async () => {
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
  });

  it('allows entering an event code on the landing page to reach the attendee dashboard without login', async () => {
    const user = userEvent.setup();
    sessionStorage.setItem('sss_mock_signed_in', 'false');
    renderApp(['/']);

    const codeInput = await screen.findByLabelText(/enter event code/i);
    await user.type(codeInput, '9f2c1a7b');
    await user.click(screen.getByRole('button', { name: /join with code/i }));

    expect(
      await screen.findByRole('heading', { name: 'Fictional Winter Wedding' }),
    ).toBeInTheDocument();
    expect(screen.getByText(/no login needed/i)).toBeInTheDocument();
    sessionStorage.removeItem('sss_mock_signed_in');
  });

  it('allows unauthenticated attendees to enter their name, view the live timetable, 3 halls, and highlighted seat', async () => {
    const user = userEvent.setup();
    // Simulate guest scanning QR while signed out
    sessionStorage.setItem('sss_mock_signed_in', 'false');
    renderApp(['/attend/e_9f2c1a7b']);

    expect(
      await screen.findByRole('heading', { name: 'Fictional Winter Wedding' }),
    ).toBeInTheDocument();
    expect(screen.getByText(/no login needed/i)).toBeInTheDocument();

    // Enter guest name and select from matching suggestions
    const nameInput = screen.getByLabelText(/enter your name/i);
    await user.type(nameInput, 'Ramesh');
    await user.click(
      await screen.findByRole('button', { name: /ramesh sharma sharma family/i }),
    );

    // Personalized welcome + live timetable + 3 halls + highlighted seat
    expect(
      await screen.findByRole('heading', { name: 'Welcome, Ramesh Sharma' }),
    ).toBeInTheDocument();
    expect(screen.getByText('Event Timetable')).toBeInTheDocument();
    expect(screen.getByText('Happening now')).toBeInTheDocument();
    expect(screen.getByText(/venue halls \(3\)/i)).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Garden Lawn' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Grand Mandap Hall' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Royal Banquet Hall' })).toBeInTheDocument();
    expect(screen.getByText('Current event here')).toBeInTheDocument();
    expect(screen.getByText('How to reach your seat')).toBeInTheDocument();
    expect(screen.getByText(/ramesh sharma \(you\)/i)).toBeInTheDocument();

    // Dynamically switch live phase to Grand Winter Dinner -> switches highlighted hall to Royal Banquet Hall
    await user.selectOptions(screen.getByLabelText(/live phase/i), 'sch_dinner');
    expect(
      await screen.findByRole('heading', { name: /royal banquet hall — winter dinner/i }),
    ).toBeInTheDocument();

    sessionStorage.removeItem('sss_mock_signed_in');
  });
});
