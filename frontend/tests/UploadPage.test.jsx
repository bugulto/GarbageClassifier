import axios from 'axios'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, test, vi } from 'vitest'
import { UploadPage } from '../src/pages/UploadPage'

vi.mock('axios', () => ({ default: { post: vi.fn() } }))

beforeEach(() => {
  axios.post.mockReset()
})

async function selectImage(user, container) {
  const file = new File(['image content'], 'plastic.png', { type: 'image/png' })
  // The file input has no associated label or implicit ARIA role.
  await user.upload(container.querySelector('input[type="file"]'), file)
  await user.selectOptions(screen.getByRole('option', { name: 'ssd' }).closest('select'), 'ssd')
  return file
}

test('selects an image, submits it, and displays the classification result', async () => {
  const user = userEvent.setup()
  axios.post.mockResolvedValue({ data: {
    job_id: 'image-job', input_type: 'image', model_type: 'ssd', status: 'completed',
    total_detections: 1, total_result_images: 1, summary: { PLASTIC: 1 },
    result_images: [{
      annotated_image_url: 'https://storage.example/plastic.jpg', detection_count: 1,
      detections: [{
        class_name: 'PLASTIC', confidence: 0.9,
        bbox: { x1: 2, y1: 3, x2: 12, y2: 14 },
      }],
    }],
  } })
  const { container } = render(<UploadPage />)
  const submit = screen.getByRole('button', { name: 'Analyse Garbage' })
  expect(submit).toBeDisabled()

  const file = await selectImage(user, container)
  expect(screen.getByText('plastic.png')).toBeVisible()
  expect(submit).toBeEnabled()
  await user.click(submit)

  expect(await screen.findByText('Analysis Summary')).toBeVisible()
  expect(screen.getByRole('img', { name: 'Result 1' })).toHaveAttribute('src', 'https://storage.example/plastic.jpg')
  const table = screen.getByRole('table')
  expect(within(table).getByText('PLASTIC')).toBeVisible()
  expect(within(table).getByText('90.0%')).toBeVisible()
  expect(screen.getByText('Ask about this result')).toBeVisible()
  expect(axios.post).toHaveBeenCalledTimes(1)
  const [url, form] = axios.post.mock.calls[0]
  expect(url).toMatch(/\/api\/upload\/$/)
  expect(form.get('file')).toEqual(file)
  expect(form.get('input_type')).toBe('image')
  expect(form.get('model_type')).toBe('ssd')
})

test('displays an upload error and re-enables the upload button', async () => {
  const user = userEvent.setup()
  axios.post.mockRejectedValue({ response: { data: { error: 'Modal inference request timed out.' } } })
  const { container } = render(<UploadPage />)
  await selectImage(user, container)

  await user.click(screen.getByRole('button', { name: 'Analyse Garbage' }))

  expect(await screen.findByText('Upload failed: Modal inference request timed out.')).toBeVisible()
  await waitFor(() => expect(screen.getByRole('button', { name: 'Analyse Garbage' })).toBeEnabled())
  expect(screen.queryByText('Analysis Summary')).not.toBeInTheDocument()
})

