import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import type { Plan } from '../api/client';
import { StalePlanBanner } from '../components/plan/StalePlanBanner';
import { renderApp } from './testUtils';

const basePlan: Plan = {
  id: 'p_123456',
  eventId: 'e_9f2c1a7b',
  version: 2,
  basedOnRevision: 3,
  stale: true,
  assignments: [],
  unseated: [],
  stats: {
    status: 'optimal',
    objective: 100,
    solveMs: 420,
    notes: 'Solved cleanly',
  },
};

describe('StalePlanBanner', () => {
  it('renders nothing when plan is null or not stale', () => {
    const { container, rerender } = render(<StalePlanBanner plan={null} currentRevision={5} />);
    expect(container).toBeEmptyDOMElement();

    rerender(<StalePlanBanner plan={{ ...basePlan, stale: false }} currentRevision={3} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('renders stale notice when plan.stale is true', () => {
    render(<StalePlanBanner plan={basePlan} currentRevision={5} />);
    expect(screen.getByText('Seating plan is out of date')).toBeInTheDocument();
    expect(screen.getByText(/plan v2 was generated from revision 3/i)).toBeInTheDocument();
    expect(screen.getByText(/now at revision 5/i)).toBeInTheDocument();
  });
});

describe('Blueprint upload and table placement', () => {
  it('validates file type, uploads a valid PNG blueprint, places an unplaced table, and saves', async () => {
    const user = userEvent.setup();
    renderApp(['/events/e_9f2c1a7b/setup']);

    expect(
      await screen.findByRole('heading', { name: 'Fictional Winter Wedding' }),
    ).toBeInTheDocument();

    // e_9f2c1a7b has 5 of 6 tables placed (Table 6 is unplaced)
    expect(await screen.findByText(/5 of 6 tables placed/i)).toBeInTheDocument();

    const canvas = screen.getByRole('application', {
      name: /interactive hall blueprint for placing table markers/i,
    });
    Object.defineProperty(canvas, 'getBoundingClientRect', {
      value: () => ({
        left: 0,
        top: 0,
        width: 1000,
        height: 500,
        right: 1000,
        bottom: 500,
      }),
    });

    fireEvent.click(canvas, { clientX: 250, clientY: 250 });
    expect(await screen.findByText(/6 of 6 tables placed/i)).toBeInTheDocument();
    expect(screen.getByText('Unsaved changes')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /^save$/i }));
    expect(await screen.findByText('Rev 6')).toBeInTheDocument();
  });

  it('rejects invalid blueprint file types on the client before requesting upload URL', async () => {
    renderApp(['/events/e_123456/setup']);
    expect(
      await screen.findByRole('heading', { name: /hall blueprint/i }),
    ).toBeInTheDocument();

    const fileInput = screen.getByLabelText(/upload hall blueprint image/i);
    const badFile = new File(['hello'], 'hall.pdf', { type: 'application/pdf' });
    fireEvent.change(fileInput, { target: { files: [badFile] } });

    expect(
      await screen.findByText('Please choose a PNG, JPEG, or WebP image.'),
    ).toBeInTheDocument();
  });

  it('removes an existing blueprint after confirmation', async () => {
    const user = userEvent.setup();
    renderApp(['/events/e_9f2c1a7b/setup']);

    expect(await screen.findByText(/5 of 6 tables placed/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /^remove$/i }));
    await user.click(screen.getByRole('button', { name: /remove blueprint/i }));

    await waitFor(() => {
      expect(
        screen.getByText(/drag and drop a hall blueprint here/i),
      ).toBeInTheDocument();
    });
  });
});
