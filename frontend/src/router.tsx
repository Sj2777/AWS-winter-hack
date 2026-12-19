import { createBrowserRouter, Navigate, type RouteObject } from 'react-router-dom';
import { RequireAuth } from './auth/RequireAuth';
import { AppLayout } from './components/layout/AppLayout';
import { AttendeeDashboardPage } from './pages/AttendeeDashboardPage';
import { AuthCallbackPage } from './pages/AuthCallbackPage';
import { DashboardPage } from './pages/DashboardPage';
import { LandingPage } from './pages/LandingPage';
import { NotFoundPage } from './pages/NotFoundPage';
import { EventWorkspaceLayout } from './pages/workspace/EventWorkspaceLayout';
import { GuestsPage } from './pages/workspace/GuestsPage';
import { OrganiserManagePage } from './pages/workspace/OrganiserManagePage';
import { PlanPage } from './pages/workspace/PlanPage';
import { SetupPage } from './pages/workspace/SetupPage';

export const appRoutes: RouteObject[] = [
  {
    path: '/',
    element: <AppLayout />,
    children: [
      { index: true, element: <LandingPage /> },
      { path: 'auth/callback', element: <AuthCallbackPage /> },
      { path: 'attend', element: <AttendeeDashboardPage /> },
      { path: 'attend/:eventId', element: <AttendeeDashboardPage /> },
      {
        element: <RequireAuth />,
        children: [
          { path: 'events', element: <DashboardPage /> },
          {
            path: 'events/:id',
            element: <EventWorkspaceLayout />,
            children: [
              { index: true, element: <Navigate to="setup" replace /> },
              { path: 'setup', element: <SetupPage /> },
              { path: 'guests', element: <GuestsPage /> },
              { path: 'manage', element: <OrganiserManagePage /> },
              { path: 'plan', element: <PlanPage /> },
            ],
          },
        ],
      },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
];

export const router = createBrowserRouter(appRoutes);
