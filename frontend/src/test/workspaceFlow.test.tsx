import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { mockDb } from '../mocks/db';
import { renderApp } from './testUtils';

describe('Event workspace end-to-end flows', () => {
  it('completes Step 1 setup, Step 2 manual + CSV guests, Step 3 readiness, and Generate plan notice', async () => {
    mockDb.reset(true);
    const user = userEvent.setup();
    renderApp(['/events']);

    // Create new event
    await user.click(await screen.findByRole('button', { name: /create first event/i }));
    const createDialog = screen.getByRole('dialog');
    await user.type(within(createDialog).getByLabelText(/event name/i), 'Winter Shaadi');
    await user.click(within(createDialog).getByRole('button', { name: /^create event$/i }));

    expect(await screen.findByRole('heading', { name: 'Winter Shaadi' })).toBeInTheDocument();

    // Step 1: Add 2 tables, tag one warm and one accessible, save
    const tableCountInput = screen.getByLabelText(/number of tables/i);
    await user.clear(tableCountInput);
    await user.type(tableCountInput, '2');
    await user.click(screen.getByRole('button', { name: /^apply$/i }));

    expect(screen.getByText('Tables (2)')).toBeInTheDocument();
    const warmButtons = screen.getAllByRole('button', {
      name: /warm table \(away from draught\)/i,
    });
    const accessibleButtons = screen.getAllByRole('button', {
      name: /wheelchair accessible/i,
    });
    await user.click(warmButtons[0]!);
    await user.click(accessibleButtons[1]!);

    await user.click(screen.getByRole('button', { name: /^save$/i }));
    expect(await screen.findByText('Rev 1')).toBeInTheDocument();

    // Navigate to Step 2 Guests
    await user.click(screen.getByRole('link', { name: /2\. guests/i }));
    expect(await screen.findByLabelText(/add family/i)).toBeInTheDocument();

    // Manual entry: add family + 1 uncertain senior member
    await user.type(screen.getByLabelText(/add family/i), 'Mehta family');
    await user.click(screen.getByRole('button', { name: /add family/i }));

    await user.type(screen.getByLabelText(/^name$/i), 'Dada Mehta');
    const ageInput = screen.getByLabelText(/^age$/i);
    await user.clear(ageInput);
    await user.type(ageInput, '74');
    const addForm = screen.getByText(/add member to mehta family/i).closest('form')!;
    await user.click(within(addForm).getByLabelText(/uncertain/i));
    await user.click(within(addForm).getByRole('button', { name: /add member/i }));

    expect(screen.getByText('1 total')).toBeInTheDocument();
    expect(screen.getAllByText('1 uncertain').length).toBeGreaterThanOrEqual(1);

    // CSV import tab: invalid CSV blocks Apply, valid CSV with duplicate warning appends
    await user.click(screen.getByRole('tab', { name: /import csv/i }));
    const csvBox = screen.getByLabelText(/csv content/i);
    fireEvent.change(csvBox, {
      target: { value: 'family,name,age,uncertain,wheelchair\nVerma,,40,no,no' },
    });
    await user.click(screen.getByRole('button', { name: /preview import/i }));

    expect(await screen.findByText(/name is required\./i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /apply to draft/i })).toBeDisabled();

    fireEvent.change(csvBox, {
      target: {
        value: [
          'family,name,age,uncertain,wheelchair',
          'Sharma,Ramesh Sharma,72,yes,no',
          'Sharma,Ramesh Sharma,72,yes,no',
        ].join('\n'),
      },
    });
    await user.click(screen.getByRole('button', { name: /preview import/i }));
    expect(
      await screen.findByText(/duplicate name and age within the family\./i),
    ).toBeInTheDocument();

    const applyBtn = screen.getByRole('button', { name: /apply to draft/i });
    expect(applyBtn).toBeEnabled();
    await user.click(applyBtn);

    expect(await screen.findByText('3 total')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /^save$/i }));
    expect(await screen.findByText('Rev 2')).toBeInTheDocument();

    // Step 3: Readiness + Generate plan notice
    await user.click(screen.getByRole('link', { name: /3\. plan/i }));
    expect(await screen.findByText('Event is ready for seating')).toBeInTheDocument();
    expect(screen.getByText('3 / 20 seats held (15%)')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /generate plan/i }));
    expect(await screen.findByRole('region', { name: /seating map/i })).toBeInTheDocument();
    expect(screen.getByText(/3 seated/i)).toBeInTheDocument();
    await user.type(screen.getByLabelText(/search guest, family, or table on map/i), 'Sharma');
    const rameshButtons = screen.getAllByRole('button', { name: /ramesh sharma/i });
    expect(rameshButtons.length).toBeGreaterThan(0);
    await user.click(rameshButtons[0]!);
    expect(
      screen.getByRole('region', { name: /mini profile for ramesh sharma/i }),
    ).toBeInTheDocument();
  }, 15000);

  it('guards unsaved changes when switching steps', async () => {
    const user = userEvent.setup();
    renderApp(['/events/e_123456/setup']);

    expect(await screen.findByRole('heading', { name: 'Fictional Empty Event' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /add table/i }));
    expect(screen.getByText('Unsaved changes')).toBeInTheDocument();

    await user.click(screen.getByRole('link', { name: /2\. guests/i }));
    expect(await screen.findByText('Leave with unsaved changes?')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /stay on page/i }));
    expect(screen.queryByText('Leave with unsaved changes?')).not.toBeInTheDocument();
    expect(screen.getByText('Tables (1)')).toBeInTheDocument();

    await user.click(screen.getByRole('link', { name: /2\. guests/i }));
    await user.click(screen.getByRole('button', { name: /leave without saving/i }));
    expect(await screen.findByLabelText(/add family/i)).toBeInTheDocument();
  });

  it('shows 409 conflict dialog when another tab updates the event revision', async () => {
    const user = userEvent.setup();
    renderApp(['/events/e_9f2c1a7b/setup']);

    expect(
      await screen.findByRole('heading', { name: 'Fictional Winter Wedding' }),
    ).toBeInTheDocument();
    expect(screen.getByText('Rev 5')).toBeInTheDocument();

    // Edit locally
    await user.click(screen.getByRole('button', { name: /add table/i }));

    // Simulate another tab saving revision 6 on the server
    const serverEvent = mockDb.events.get('e_9f2c1a7b')!;
    mockDb.events.set('e_9f2c1a7b', { ...serverEvent, revision: 6 });

    await user.click(screen.getByRole('button', { name: /^save$/i }));

    expect(await screen.findByText('This event changed elsewhere')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /reload latest/i }));

    await waitFor(() => {
      expect(screen.getByText('Rev 6')).toBeInTheDocument();
    });
    expect(screen.getByText('Tables (6)')).toBeInTheDocument();
  });

  it('shows a 404 view for an unknown event id', async () => {
    renderApp(['/events/e_nonexistent']);
    expect(await screen.findByText('Event not found')).toBeInTheDocument();
  });

  it('keeps 400-guest list collapsed by default and searchable', async () => {
    const families = Array.from({ length: 100 }, (_, fi) => ({
      id: `f_scale${String(fi).padStart(4, '0')}`,
      name: `Family ${fi + 1}`,
      members: Array.from({ length: 4 }, (__, mi) => ({
        id: `m_s${String(fi).padStart(3, '0')}${String(mi).padStart(3, '0')}`,
        name: fi === 42 && mi === 0 ? 'Unique Target Guest' : `Guest ${fi + 1}-${mi + 1}`,
        age: 30 + mi * 10,
        uncertain: mi === 3,
        wheelchair: false,
      })),
    }));

    const baseEvent = mockDb.events.get('e_123456')!;
    mockDb.events.set('e_123456', { ...baseEvent, families });

    const user = userEvent.setup();
    expect(user).toBeDefined();
    renderApp(['/events/e_123456/guests']);

    expect(await screen.findByText('400 total')).toBeInTheDocument();
    expect(screen.getByText('300 confirmed')).toBeInTheDocument();
    expect(screen.getByText('100 uncertain')).toBeInTheDocument();
    // Collapsed by default so individual members are not mounted
    expect(screen.queryByDisplayValue('Unique Target Guest')).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/search families or guests/i), {
      target: { value: 'Unique Target' },
    });
    expect(screen.getByDisplayValue('Unique Target Guest')).toBeInTheDocument();
  }, 15000);
});
