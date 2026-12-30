import React from 'react';
import { render, screen } from '@testing-library/react';
import App from './App';

test('redirects the root route to the dashboard', async () => {
  render(<App />);
  expect(await screen.findByText('Welcome to your fitness tracker.')).toBeInTheDocument();
});
