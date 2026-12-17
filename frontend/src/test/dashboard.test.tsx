import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { mockDb } from '../mocks/db';
import { renderApp } from './testUtils';

describe('DashboardPage', () => {
  it('shows empty state when the user has no events', async () => {
    mockDb.reset(true);
    renderApp(['/events']);

    expect(
      await screen.findByText('No events yet — create your first event'),
    ).toBeInTheDocument();
  });

  it('creates an event and navigates to Step 1 Setup', async () => {
    mockDb.reset(true);
    const user = userEvent.setup();
    renderApp(['/events']);

    const createBtn = await screen.findByRole('button', { name: /create first event/i });
    await user.click(createBtn);

    const dialog = screen.getByRole('dialog');
    await user.type(within(dialog).getByLabelText(/event name/i), 'Kapoor Winter Reception');
    await user.type(within(dialog).getByLabelText(/event date/i), '2027-01-30');
    await user.click(within(dialog).getByRole('button', { name: /^create event$/i }));

    expect(
      await screen.findByRole('heading', { name: 'Kapoor Winter Reception' }),
    ).toBeInTheDocument();
    expect(screen.getByText(/hall & table settings/i)).toBeInTheDocument();
  });

  it('renames and deletes an existing event with confirmation', async () => {
    const user = userEvent.setup();
    renderApp(['/events']);

    expect(await screen.findByText('Fictional Winter Wedding')).toBeInTheDocument();

    await user.click(
      screen.getByRole('button', { name: /edit details for fictional empty event/i }),
    );
    const input = screen.getByLabelText(/event name/i);
    await user.clear(input);
    await user.type(input, 'Renamed Sangeet');
    await user.click(screen.getByRole('button', { name: /save changes/i }));

    expect(await screen.findByText('Renamed Sangeet')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /delete renamed sangeet/i }));
    await user.click(screen.getByRole('button', { name: /^delete event$/i }));

    await waitFor(() => {
      expect(screen.queryByText('Renamed Sangeet')).not.toBeInTheDocument();
    });
  });
});
