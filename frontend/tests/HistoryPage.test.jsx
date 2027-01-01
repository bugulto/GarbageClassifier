import axios from 'axios'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, expect, test, vi } from 'vitest'
import { HistoryPage } from '../src/pages/HistoryPage'

vi.mock('axios', () => ({ default: { get: vi.fn() } }))

beforeEach(() => {
  axios.get.mockReset()
})

const imageJob = {
  job_id: 'image-job', original_filename: 'plastic.png', input_type: 'image',
  model_type: 'ssd', status: 'completed', summary: { PLASTIC: 1 },
  created_at: '2026-01-01T12:00:00Z',
}
const videoJob = {
  ...imageJob, job_id: 'video-job', original_filename: 'sample.avi', input_type: 'video',
}

test('shows loading and then renders history with a job detail link', async () => {
  axios.get.mockResolvedValue({ data: [imageJob] })
  render(<MemoryRouter><HistoryPage /></MemoryRouter>)
  expect(screen.getByText('Loading history...')).toBeVisible()

  expect(await screen.findByText('plastic.png')).toBeVisible()
  expect(screen.getByText('PLASTIC 1')).toBeVisible()
  expect(screen.getByRole('link', { name: /View/ })).toHaveAttribute('href', '/history/image-job')
  expect(screen.queryByText('Loading history...')).not.toBeInTheDocument()
})

test('filters history and resets to all jobs', async () => {
  const user = userEvent.setup()
  axios.get.mockResolvedValueOnce({ data: [imageJob, videoJob] })
    .mockResolvedValueOnce({ data: [videoJob] })
    .mockResolvedValueOnce({ data: [imageJob, videoJob] })
  render(<MemoryRouter><HistoryPage /></MemoryRouter>)
  expect(await screen.findByText('plastic.png')).toBeVisible()

  await user.selectOptions(screen.getByRole('option', { name: 'All Types' }).closest('select'), 'video')

  expect(await screen.findByText('sample.avi')).toBeVisible()
  expect(screen.queryByText('plastic.png')).not.toBeInTheDocument()
  expect(axios.get).toHaveBeenLastCalledWith(expect.stringMatching(/\/api\/results\/jobs\/$/), {
    params: { input_type: 'video' },
  })

  await user.click(screen.getByRole('button', { name: 'Reset' }))

  expect(await screen.findByText('plastic.png')).toBeVisible()
  expect(screen.getByText('sample.avi')).toBeVisible()
  expect(axios.get).toHaveBeenLastCalledWith(expect.any(String), { params: {} })
})

test('shows an empty history message', async () => {
  axios.get.mockResolvedValue({ data: [] })
  render(<MemoryRouter><HistoryPage /></MemoryRouter>)

  expect(await screen.findByText('No History')).toBeVisible()
  expect(screen.getByText('No job history found. Try adjusting your filters or uploading a file.')).toBeVisible()
})

test('shows a failed history request without displaying an empty-history message', async () => {
  axios.get.mockRejectedValue(new Error('Network unavailable'))
  render(<MemoryRouter><HistoryPage /></MemoryRouter>)

  expect(await screen.findByText('Failed to load job history.')).toBeVisible()
  await waitFor(() => expect(screen.queryByText('Loading history...')).not.toBeInTheDocument())
  expect(screen.queryByText('No History')).not.toBeInTheDocument()
})

