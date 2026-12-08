// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import { AllStarted } from './AllStarted'

afterEach(cleanup)

it('says every game has started, when the next props arrive, and links to Live', () => {
  render(<AllStarted day="Yesterday" />)
  expect(screen.getByText('All of Yesterday’s games have started.')).toBeTruthy()
  expect(screen.getByText(/from about noon ET/)).toBeTruthy()
  expect(screen.getByRole('link', { name: /Live/ }).getAttribute('href')).toBe('#/live')
})

it('says today in lower case', () => {
  render(<AllStarted day="Today" />)
  expect(screen.getByText('All of today’s games have started.')).toBeTruthy()
})
